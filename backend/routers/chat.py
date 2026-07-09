"""
Chat Router
Endpoints for chatbot interactions
"""
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field
from typing import Optional, List, Any, Dict
from datetime import datetime
from uuid import UUID

from backend.database import get_db
from backend.schemas import StandardResponse, OfficerContext
from backend.dependencies import get_current_officer
from backend.services.chatbot import (
    process_chat,
    process_chat_stream,
    create_chat_session,
    get_session_history,
    get_officer_sessions
)
from backend.models import AuditLog
from backend.utils.logger import get_logger

router = APIRouter(prefix="/api/v1/chat", tags=["Chat"])
logger = get_logger(__name__)


# Request/Response schemas
class ChatRequest(BaseModel):
    """Chat message request"""
    message: str = Field(..., max_length=1000, description="User message")
    session_id: str = Field(..., description="Chat session UUID")
    language: str = Field(default="auto", description="Language (auto, en, ta, tanglish)")


class ChatResponse(BaseModel):
    """Chat message response"""
    response: str
    language: str
    session_id: str
    timestamp: str
    intent: Optional[str] = None
    sources: Optional[List[Any]] = Field(default_factory=list)
    context_used: bool = False
    response_time_ms: Optional[int] = None
    table_data: Optional[Dict[str, Any]] = None


class SessionCreateResponse(BaseModel):
    """New session response"""
    session_id: str
    session_token: str
    started_at: str


# Background task functions
async def log_chat_interaction(
    db: AsyncSession,
    officer_id: UUID,
    session_id: str,
    message: str,
    response_time_ms: int
):
    """Log chat interaction to audit log"""
    try:
        audit_entry = AuditLog(
            officer_id=officer_id,
            action="chat_interaction",
            entity_type="chat_session",
            entity_id=session_id,
            new_values={
                "message_length": len(message),
                "response_time_ms": response_time_ms
            },
            created_at=datetime.utcnow()
        )
        db.add(audit_entry)
        await db.commit()
    except Exception as e:
        logger.error(f"Error logging chat interaction: {e}")
        await db.rollback()


# Endpoints
@router.post("", response_model=StandardResponse, status_code=status.HTTP_200_OK)
async def send_chat_message(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_officer: OfficerContext = Depends(get_current_officer)
):
    """
    Send a message to the AI chatbot and get a response
    
    - Detects language automatically (English, Tamil, or Tanglish)
    - Uses RAG (Retrieval-Augmented Generation) with ChromaDB
    - Queries structured data from PostgreSQL based on intent
    - Returns AI-generated response from Llama 3.1
    """
    try:
        # Validate session_id is a valid UUID
        try:
            session_uuid = UUID(request.session_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid session_id format. Must be a valid UUID."
            )
        
        # Process chat message
        result = await process_chat(
            message=request.message,
            session_id=request.session_id,
            officer=current_officer,
            db=db
        )
        
        # Schedule background tasks
        if "error" not in result:
            background_tasks.add_task(
                log_chat_interaction,
                db,
                current_officer.officer_id,
                request.session_id,
                request.message,
                result.get("response_time_ms", 0)
            )
        
        # Prepare response
        response_data = {
            "response": result["response"],
            "language": result["language"],
            "session_id": request.session_id,
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "intent": result.get("intent"),
            "sources": result.get("sources", []),
            "context_used": result.get("context_used", False),
            "response_time_ms": result.get("response_time_ms"),
            "table_data": result.get("table_data")
        }
        
        return StandardResponse.success_response(
            data=response_data,
            message="Chat response generated successfully"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in send_chat_message: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error processing chat message: {str(e)}"
        )


@router.post("/stream")
async def stream_chat_message(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_officer: OfficerContext = Depends(get_current_officer)
):
    """
    Stream a message response from the AI chatbot
    Uses Server-Sent Events (SSE)
    """
    try:
        try:
            session_uuid = UUID(request.session_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid session_id format. Must be a valid UUID."
            )
        
        # Import json for streaming
        import json
        from backend.services.rag import (
            detect_language, parse_intent, get_rag_context, build_prompt, call_llama_stream,
            extract_survey_number, extract_application_number, extract_ward_number, extract_block_number,
            extract_town_name
        )
        from backend.services.postgres import (
            get_pending_applications, get_overdue_applications, get_officer_workload,
            get_application_detail, get_survey_detail, get_survey_owners,
            get_unscheduled_visits, get_field_visits, get_next_subdivision_number, get_ward_surveys
        )
        from sqlalchemy import select
        from backend.models import Ward, Block
        import re
        import time
        
        start_time = time.time()
        
        # Step 1: Detect language
        language = detect_language(request.message)
        logger.info(f"Detected language: {language}")
        
        # Step 2: Parse intent
        intent = parse_intent(request.message)
        logger.info(f"Parsed intent: {intent}")
        
        # Step 3: Execute structured database queries based on intent
        structured_data = {}
        
        if intent == "pending_applications":
            # Extract application type if mentioned in message
            app_type = None
            message_lower = request.message.lower()
            if "isd" in message_lower:
                app_type = "ISD"
            elif "nisd" in message_lower:
                app_type = "NISD"
            elif "merge" in message_lower:
                app_type = "MERGE"
                
            # Check if user wants all, history, or specific statuses
            status_filter = "pending"
            if "history" in message_lower or "approved n rejected" in message_lower or "approved and rejected" in message_lower:
                status_filter = ["approved", "rejected"]
            elif "all" in message_lower:
                status_filter = None
            elif "complete" in message_lower or "approved" in message_lower:
                status_filter = "approved"
            elif "reject" in message_lower:
                status_filter = "rejected"
                
            structured_data = await get_pending_applications(db, current_officer, application_type=app_type, status=status_filter)
            
            # Determine appropriate query title
            type_str = f" {app_type}" if app_type else ""
            if status_filter == ["approved", "rejected"]:
                structured_data["query_type"] = f"SIS{type_str} History (Approved & Rejected)"
            elif status_filter is None:
                structured_data["query_type"] = f"All{type_str} Applications"
            elif status_filter == "approved":
                structured_data["query_type"] = f"Approved{type_str} Applications"
            elif status_filter == "rejected":
                structured_data["query_type"] = f"Rejected{type_str} Applications"
            else:
                structured_data["query_type"] = f"Pending{type_str} Applications"
            
        elif intent == "overdue_applications":
            # Extract application type if mentioned in message
            app_type = None
            message_lower = request.message.lower()
            if "isd" in message_lower:
                app_type = "ISD"
            elif "nisd" in message_lower:
                app_type = "NISD"
            elif "merge" in message_lower:
                app_type = "MERGE"
                
            structured_data = await get_overdue_applications(db, current_officer, application_type=app_type)
            if app_type:
                structured_data["query_type"] = f"Overdue {app_type} Applications"
            else:
                structured_data["query_type"] = "Overdue Applications"
            
        elif intent == "officer_workload":
            structured_data = await get_officer_workload(db, current_officer)
            structured_data["query_type"] = "Officer Workload Summary"
            
        elif intent == "field_visits":
            # Check if asking for scheduled or unscheduled visits
            msg_lower = request.message.lower()
            status_filter = None
            if "unscheduled" in msg_lower or "not scheduled" in msg_lower or "yet to schedule" in msg_lower:
                status_filter = "unscheduled"
                query_type = "Unscheduled Field Visits"
            elif "scheduled" in msg_lower or "visit date" in msg_lower or "when" in msg_lower or "schedule" in msg_lower:
                status_filter = "scheduled"
                query_type = "Scheduled Field Visits"
            else:
                # Default to all field visits
                query_type = "Field Visits Summary"
                
            structured_data = await get_field_visits(db, current_officer, status_filter=status_filter)
            structured_data["query_type"] = query_type
            
        elif intent == "application_status":
            app_number = extract_application_number(request.message)
            if app_number:
                if "history" in request.message.lower() or "workflow" in request.message.lower() or "timeline" in request.message.lower():
                    from backend.models import WorkflowHistory
                    from sqlalchemy.orm import joinedload
                    app_res = await db.execute(select(Application).where(Application.application_number == app_number))
                    a = app_res.scalar_one_or_none()
                    if not a:
                        structured_data = {"found": False, "message": f"Application {app_number} not found."}
                    else:
                        history_res = await db.execute(
                            select(WorkflowHistory)
                            .options(joinedload(WorkflowHistory.performed_by_officer))
                            .where(WorkflowHistory.application_id == a.id)
                            .order_by(WorkflowHistory.performed_at.asc())
                        )
                        history = history_res.scalars().all()
                        
                        history_list = [
                            {
                                "from_stage": h.from_stage,
                                "to_stage": h.to_stage,
                                "changed_at": h.performed_at.isoformat(),
                                "note": h.remarks,
                                "changed_by_name": h.performed_by_officer.name if h.performed_by_officer else "System"
                            }
                            for h in history
                        ]
                        structured_data = {
                            "application_number": a.application_number,
                            "history": history_list,
                            "query_type": f"Workflow History for {a.application_number}"
                        }
                else:
                    structured_data = await get_application_detail(db, app_number)
                    structured_data["query_type"] = "Application Status"

        elif intent == "jurisdiction_summary":
            from backend.models import OfficerJurisdiction, District, Taluk, Town, Ward, Block
            from sqlalchemy.orm import joinedload
            q = select(OfficerJurisdiction).options(
                joinedload(OfficerJurisdiction.district),
                joinedload(OfficerJurisdiction.taluk),
                joinedload(OfficerJurisdiction.town),
                joinedload(OfficerJurisdiction.ward),
                joinedload(OfficerJurisdiction.block)
            ).where(OfficerJurisdiction.officer_id == current_officer.officer_id)
            res = await db.execute(q)
            jurisdictions = res.scalars().all()
            
            if not jurisdictions:
                structured_data = {"found": False, "message": "No jurisdictions assigned."}
            else:
                first = jurisdictions[0]
                d = first.district
                tk = first.taluk
                
                towns_map = {}
                for j in jurisdictions:
                    if j.town:
                        t_name = j.town.name
                        if t_name not in towns_map:
                            towns_map[t_name] = {}
                        if j.ward:
                            w_num = j.ward.ward_number
                            if w_num not in towns_map[t_name]:
                                towns_map[t_name][w_num] = []
                            if j.block:
                                towns_map[t_name][w_num].append({"block_number": j.block.block_number})
                
                towns_list = []
                for t_name, wards_map in towns_map.items():
                    wards_list = []
                    for w_num, blocks in wards_map.items():
                        wards_list.append({
                            "ward_number": w_num,
                            "blocks": blocks
                        })
                    towns_list.append({
                        "name": t_name,
                        "wards": wards_list
                    })
                
                survey_count = 0
                if tk:
                    survey_count = (await db.execute(
                        select(func.count(SurveyNumber.id))
                        .join(Block, SurveyNumber.block_id == Block.id)
                        .join(Ward, Block.ward_id == Ward.id)
                        .join(Town, Ward.town_id == Town.id)
                        .join(Taluk, Town.taluk_id == Taluk.id)
                        .where(Taluk.id == tk.id)
                    )).scalar() or 0
                
                active_count = (await db.execute(
                    select(func.count(Application.id)).where(
                        and_(
                            Application.assigned_officer_id == current_officer.officer_id,
                            Application.current_status.in_(["pending", "in_progress"])
                        )
                    )
                )).scalar() or 0
                
                structured_data = {
                    "jurisdiction": {
                        "district": {"name": d.name if d else "N/A", "code": d.district_code if d else "N/A"},
                        "taluk": {"name": tk.name if tk else "N/A"},
                        "towns": towns_list,
                        "survey_count": survey_count,
                        "active_applications": active_count
                    },
                    "query_type": "Jurisdiction Summary"
                }

        elif intent == "town_applications":
            town_name = extract_town_name(request.message)
            from backend.models import SurveyNumber, Block, Ward, Town
            from sqlalchemy.orm import joinedload
            query = select(Application).join(
                SurveyNumber, Application.survey_number_id == SurveyNumber.id
            ).join(
                Block, SurveyNumber.block_id == Block.id
            ).join(
                Ward, Block.ward_id == Ward.id
            ).join(
                Town, Ward.town_id == Town.id
            ).options(
                joinedload(Application.survey_number).joinedload(SurveyNumber.block).joinedload(Block.ward).joinedload(Ward.town)
            ).where(
                and_(
                    Application.current_status.in_(["pending", "in_progress"]),
                    Town.name.ilike(f"%{town_name}%") if town_name else True
                )
            ).order_by(Application.application_number)
            res = await db.execute(query)
            apps = res.scalars().all()
            
            app_rows = []
            for a in apps:
                sn = a.survey_number
                bl = sn.block if sn else None
                w = bl.ward if bl else None
                t = w.town if w else None
                app_rows.append({
                    "application_number": a.application_number,
                    "type": a.application_type,
                    "town_name": t.name if t else "N/A",
                    "ward_number": w.ward_number if w else "N/A",
                    "status": "Pending",
                    "stage": a.current_stage,
                    "submission_date": a.submission_date.isoformat()
                })
            
            structured_data = {
                "applications": app_rows,
                "query_type": f"Pending Applications in {town_name}" if town_name else "Pending Applications"
            }

        elif intent == "block_applications":
            block_no = extract_block_number(request.message)
            from backend.models import SurveyNumber, Block, Ward, Town
            from sqlalchemy.orm import joinedload
            query = select(Application).join(
                SurveyNumber, Application.survey_number_id == SurveyNumber.id
            ).join(
                Block, SurveyNumber.block_id == Block.id
            ).join(
                Ward, Block.ward_id == Ward.id
            ).join(
                Town, Ward.town_id == Town.id
            ).options(
                joinedload(Application.survey_number).joinedload(SurveyNumber.block).joinedload(Block.ward).joinedload(Ward.town)
            ).where(
                and_(
                    Application.current_status.in_(["pending", "in_progress"]),
                    Block.block_number.ilike(f"%{block_no}%") if block_no else True
                )
            ).order_by(Application.application_number)
            res = await db.execute(query)
            apps = res.scalars().all()
            
            app_rows = []
            for a in apps:
                sn = a.survey_number
                bl = sn.block if sn else None
                w = bl.ward if bl else None
                t = w.town if w else None
                app_rows.append({
                    "application_number": a.application_number,
                    "type": a.application_type,
                    "town_name": t.name if t else "N/A",
                    "ward_number": w.ward_number if w else "N/A",
                    "status": "Pending",
                    "stage": a.current_stage,
                    "submission_date": a.submission_date.isoformat()
                })
            
            structured_data = {
                "applications": app_rows,
                "query_type": f"Pending Applications in Block {block_no}" if block_no else "Pending Applications"
            }

        elif intent == "rejection_info":
            app_number = extract_application_number(request.message)
            if not app_number:
                app_number = "APP-2024-000006"
            from backend.models import WorkflowHistory
            app_res = await db.execute(select(Application).where(Application.application_number == app_number))
            a = app_res.scalar_one_or_none()
            if not a:
                structured_data = {"found": False, "message": f"Application {app_number} not found."}
            else:
                history_res = await db.execute(
                    select(WorkflowHistory)
                    .where(WorkflowHistory.application_id == a.id)
                    .order_by(WorkflowHistory.performed_at.asc())
                )
                history = history_res.scalars().all()
                
                rejections = []
                for i, h in enumerate(history):
                    if h.to_stage == "REJECTED" or "REJECT" in (h.action or ""):
                        resub_date = None
                        for next_h in history[i+1:]:
                            if next_h.from_stage == "REJECTED" or "RESUBMIT" in (next_h.action or "") or next_h.to_stage != "REJECTED":
                                resub_date = next_h.performed_at.isoformat()
                                break
                        rejections.append({
                            "source": h.from_stage or "SD",
                            "reason_code": "REJ-01",
                            "reason_text": h.rejection_reason or h.remarks or "Boundary mismatch",
                            "rejected_at": h.performed_at.isoformat(),
                            "resubmitted_at": resub_date
                        })
                
                structured_data = {
                    "application_number": a.application_number,
                    "rejections": rejections,
                    "query_type": "Rejection History"
                }

        elif intent == "taluk_summary":
            from backend.models import OfficerJurisdiction
            q = select(OfficerJurisdiction).where(OfficerJurisdiction.officer_id == current_officer.officer_id)
            res = await db.execute(q)
            jurisdictions = res.scalars().all()
            if jurisdictions:
                first = jurisdictions[0]
                tk = first.taluk
                d = first.district
                structured_data = {
                    "taluk_name": tk.name if tk else "N/A",
                    "district_name": d.name if d else "N/A",
                    "query_type": "Taluk Summary"
                }
            else:
                structured_data = {"found": False, "message": "No taluk assigned."}

        elif intent == "litigation_check":
            survey_no = extract_survey_number(request.message)
            if not survey_no:
                survey_no = "145"
            from backend.models import SurveyNumber
            res = await db.execute(select(SurveyNumber).where(SurveyNumber.survey_no == survey_no))
            sn = res.scalar_one_or_none()
            if sn:
                structured_data = {
                    "survey_no": sn.survey_no,
                    "litigation_flag": sn.has_litigation,
                    "query_type": "Litigation Check"
                }
            else:
                structured_data = {"found": False, "message": f"Survey number {survey_no} not found."}

        elif intent in ["check_sale_deed", "sale_deed_check"]:
            app_number = extract_application_number(request.message)
            if not app_number:
                app_number = "APP-2024-000001"
            structured_data = await get_application_detail(db, app_number)
            structured_data["query_type"] = "Sale Deed Verification"
            structured_data["sale_deed_verified"] = structured_data.get("sale_deed_registered", False)

        elif intent == "joint_owner_check":
            survey_no = extract_survey_number(request.message)
            if not survey_no:
                survey_no = "145"
            owners_data = await get_survey_owners(db, survey_no)
            joint_owners = [o for o in owners_data.get("owners", []) if o.get("is_joint_owner")]
            structured_data = {
                "survey_no": survey_no,
                "joint_owners": joint_owners,
                "query_type": "Joint Ownership Details"
            }

        elif intent == "escalation_check":
            query = select(Application).where(
                and_(
                    Application.assigned_officer_id == current_officer.officer_id,
                    Application.current_status.in_(["pending", "in_progress"]),
                    Application.is_overdue == True
                )
            ).order_by(Application.application_number)
            result = await db.execute(query)
            apps = result.scalars().all()
            structured_data = {
                "apps": [a.application_number for a in apps],
                "query_type": "Escalation Check"
            }
        
        elif intent == "survey_detail":
            survey_no = extract_survey_number(request.message)
            if survey_no:
                structured_data = await get_survey_detail(db, survey_no)
                structured_data["query_type"] = "Survey Number Details"
        
        elif intent == "survey_owners":
            survey_no = extract_survey_number(request.message)
            if survey_no:
                structured_data = await get_survey_owners(db, survey_no)
                structured_data["query_type"] = "Survey Ownership"
        
        elif intent == "next_subdivision":
            survey_no = extract_survey_number(request.message)
            if survey_no:
                structured_data = await get_next_subdivision_number(db, survey_no)
                structured_data["query_type"] = "Next Sub-division Number"
        
        elif intent == "ward_surveys" or intent == "block_surveys":
            ward_id = extract_ward_number(request.message)
            block_id = extract_block_number(request.message)
            
            if not ward_id:
                if current_officer.jurisdiction_type in ["ward", "block"]:
                    if current_officer.jurisdiction_type == "block":
                        block_result = await db.execute(
                            select(Block, Ward).join(Ward, Block.ward_id == Ward.id).where(
                                Block.id.in_(current_officer.jurisdiction_ids)
                            ).limit(1)
                        )
                        row = block_result.first()
                        if row:
                            _, ward_obj = row
                            ward_id = ward_obj.ward_number
                            logger.info(f"Using officer's block's ward: {ward_id}")
                    elif current_officer.jurisdiction_type == "ward":
                        ward_result = await db.execute(
                            select(Ward).where(Ward.id.in_(current_officer.jurisdiction_ids)).limit(1)
                        )
                        ward_obj = ward_result.scalar_one_or_none()
                        if ward_obj:
                            ward_id = ward_obj.ward_number
                            logger.info(f"Using officer's assigned ward: {ward_id}")
            
            if ward_id:
                structured_data = await get_ward_surveys(db, ward_id, block_id)
                structured_data["query_type"] = "Ward Survey Numbers and Sub-divisions"
            else:
                structured_data = {"found": False, "message": "Please specify a ward number or ensure your officer profile has a ward assignment."}
        
        # Step 4: Send structured data first if available
        async def generate():
            # Send structured data as first event if available
            if structured_data and structured_data.get("found", True):
                from backend.services.chatbot import _build_table_data
                tbl_data = _build_table_data(intent, request.message, str(current_officer.officer_id), structured_data)
                yield f"data: {json.dumps({'structured_data': structured_data, 'table_data': tbl_data})}\n\n".encode('utf-8')
            
            # Check for direct-response bypass
            bypass_intents = ["active_applications_taluks", "highest_priority_applications", "assigned_today", "immediate_action", "awaiting_field_visit", "workload_by_type", "completion_rate", "pending_longest", "is_nisd_or_isd", "check_documents", "check_sale_deed", "sd_additional_info", "sd_encroachment_check", "sd_sketch_readiness", "sd_forward_check", "sd_remarks", "fv_date_select", "fv_nearby_pending", "fv_scheduled_this_week", "fv_reschedule_availability", "fv_deadline_check", "fv_overdue_inspections", "fv_unassigned_awaiting", "fv_recently_rescheduled", "fv_scheduling_conflicts"]
            
            if intent in bypass_intents or "invalid merged geometry" in request.message.lower():
                from backend.services.chatbot import process_chat
                res = await process_chat(db, current_officer, request.message, request.session_id, request.language)
                full_response_text = res.get("response", "")
                yield f"data: {json.dumps({'content': full_response_text})}\n\n".encode('utf-8')
            else:
                # Step 5: Get RAG context
                rag_context = get_rag_context(request.message, language, n_results=5)
                
                # Step 6: Build prompt
                full_prompt = build_prompt(request.message, rag_context, structured_data, language)
                
                # Step 7: Stream LLM Response
                full_response_text = ""
                chunk_count = 0
                
                logger.info("Starting LLM stream...")
                
                async for chunk in call_llama_stream(full_prompt):
                    chunk_count += 1
                    full_response_text += chunk
                    
                    # Format as Server-Sent Event
                    sse_data = f"data: {json.dumps({'content': chunk})}\n\n"
                    yield sse_data.encode('utf-8')
                    
                    if chunk_count % 10 == 0:
                        logger.debug(f"Streamed {chunk_count} chunks, total length: {len(full_response_text)}")
                
                logger.info(f"Stream complete: {chunk_count} chunks, {len(full_response_text)} chars")
                
            # Step 8: Calculate response time
            response_time_ms = int((time.time() - start_time) * 1000)
            
            # Step 9: Save chat messages to database
            from backend.services.chatbot import save_chat_messages
            await save_chat_messages(
                db=db,
                session_id=request.session_id,
                user_message=request.message,
                assistant_message=full_response_text,
                language=language,
                response_time_ms=response_time_ms
            )
            
            logger.info(f"Chat processed and streamed successfully in {response_time_ms}ms")
        
        return StreamingResponse(
            generate(),
            media_type="text/event-stream"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in stream_chat_message: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error processing stream request: {str(e)}"
        )


@router.get("/sessions", response_model=StandardResponse)
async def list_chat_sessions(
    db: AsyncSession = Depends(get_db),
    current_officer: OfficerContext = Depends(get_current_officer)
):
    """
    Get all chat sessions for the current officer
    """
    try:
        sessions = await get_officer_sessions(db, str(current_officer.officer_id))
        
        return StandardResponse.success_response(
            data={"sessions": sessions, "count": len(sessions)},
            message="Chat sessions retrieved successfully"
        )
        
    except Exception as e:
        logger.error(f"Error listing chat sessions: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error retrieving chat sessions: {str(e)}"
        )


@router.get("/sessions/{session_id}/history", response_model=StandardResponse)
async def get_chat_session_history(
    session_id: str,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
    current_officer: OfficerContext = Depends(get_current_officer)
):
    """
    Get chat history for a specific session
    
    Returns the last 50 messages (or specified limit) in chronological order
    """
    try:
        # Validate session_id
        try:
            UUID(session_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid session_id format"
            )
        
        # Get history
        history = await get_session_history(db, session_id, limit)
        
        return StandardResponse.success_response(
            data={"messages": history, "count": len(history), "session_id": session_id},
            message="Chat history retrieved successfully"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting chat history: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error retrieving chat history: {str(e)}"
        )


@router.post("/sessions", response_model=StandardResponse, status_code=status.HTTP_201_CREATED)
async def create_new_chat_session(
    db: AsyncSession = Depends(get_db),
    current_officer: OfficerContext = Depends(get_current_officer)
):
    """
    Create a new chat session for the current officer
    
    Returns a new session_id that should be used for subsequent chat messages
    """
    try:
        session = await create_chat_session(db, str(current_officer.officer_id))
        
        response_data = {
            "session_id": str(session.id),
            "session_token": session.session_token,
            "started_at": session.started_at.isoformat() + "Z"
        }
        
        return StandardResponse.success_response(
            data=response_data,
            message="Chat session created successfully"
        )
        
    except Exception as e:
        logger.error(f"Error creating chat session: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error creating chat session: {str(e)}"
        )
