"""
Main chatbot service - RAG orchestration
"""
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Dict, Any
from datetime import datetime
import time

from backend.schemas import OfficerContext
from backend.services.rag import (
    detect_language,
    get_rag_context,
    build_prompt,
    build_html_response,
    call_llama,
    call_llama_stream,
    parse_intent
)
from backend.services.postgres import (
    get_pending_applications,
    get_overdue_applications,
    get_officer_workload,
    get_application_detail,
    get_survey_detail,
    get_survey_owners,
    get_unscheduled_visits,
    get_next_subdivision_number,
    get_ward_surveys,
    get_all_surveys_in_jurisdiction,
    get_merge_application_detail,
    get_officer_applications
)
from backend.models import ChatSession, ChatMessage
from backend.utils.logger import get_logger
from sqlalchemy import select

logger = get_logger(__name__)


def _extract_app_number_from_context(message: str, chat_history: list = None) -> str:
    """
    Extract application number from current message or recent chat history.
    Handles references like "this application", "that application", etc.
    
    Returns:
        Application number in uppercase, or None if not found
    """
    import re
    
    # Pattern 1: Standard format (ISD|NISD|MERGE)/XX/YYYY/NNN
    app_match = re.search(r'(ISD|NISD|MERGE)/\w+/\d+/\d+', message, re.IGNORECASE)
    if app_match:
        return app_match.group(0).upper()
    
    # Pattern 2: APP-YYYY-NNNNNN format
    app_match = re.search(r'APP-\d{4}-\d{6}', message, re.IGNORECASE)
    if app_match:
        return app_match.group(0).upper()
    
    # Pattern 3: Check if user is referring to a previous application
    reference_keywords = ["this", "that", "the", "same", "இந்த", "அந்த"]
    if any(keyword in message.lower() for keyword in reference_keywords):
        # Search chat history (last 5 messages) for application numbers
        if chat_history:
            for msg in reversed(chat_history[-5:]):  # Check last 5 messages
                content = msg.get("content", "")
                # Try both patterns in history
                app_match = re.search(r'(ISD|NISD|MERGE)/\w+/\d+/\d+', content, re.IGNORECASE)
                if not app_match:
                    app_match = re.search(r'APP-\d{4}-\d{6}', content, re.IGNORECASE)
                if app_match:
                    logger.info(f"Found application reference '{app_match.group(0)}' from chat history")
                    return app_match.group(0).upper()
    
    return None


async def process_chat(
    message: str,
    session_id: str,
    officer: OfficerContext,
    db: AsyncSession,
    chat_history: list = None
) -> Dict[str, Any]:
    """
    Main RAG orchestration function for processing chat messages
    
    Args:
        message: User's input message
        session_id: Chat session UUID
        officer: Officer context with jurisdiction info
        db: Database session
        chat_history: Optional chat history from client (sessionStorage)
        
    Returns:
        Dictionary with response, language, and metadata
    """
    start_time = time.time()
    
    try:
        # Step 0: Use provided chat history from client (no DB retrieval)
        if not chat_history:
            chat_history = []
        logger.info(f"=== CHAT CONTEXT DEBUG ===")
        logger.info(f"Received {len(chat_history)} previous messages from client")
        logger.info(f"Current message: '{message}'")
        if chat_history:
            for i, msg in enumerate(chat_history[-3:]):  # Show last 3
                logger.info(f"  History[{i}]: {msg.get('role')} said: {msg.get('content', '')[:50]}...")
        
        # Step 1: Detect language
        language = detect_language(message)
        logger.info(f"Detected language: {language}")
        
        # Step 2: Parse intent to determine which DB query to run
        intent = parse_intent(message)
        logger.info(f"Parsed intent: {intent}")
        
        # Step 3: Execute structured database queries based on intent
        structured_data = {}
        
        if intent == "pending_applications":
            structured_data = await get_pending_applications(db, officer)
            structured_data["query_type"] = "Pending Applications"

        elif intent == "isd_applications":
            structured_data = await get_officer_applications(db, officer, application_type="ISD")
            structured_data["query_type"] = "ISD Applications"

        elif intent == "nisd_applications":
            structured_data = await get_officer_applications(db, officer, application_type="NISD")
            structured_data["query_type"] = "NISD Applications"

        elif intent == "merge_applications":
            structured_data = await get_officer_applications(db, officer, application_type="MERGE")
            structured_data["query_type"] = "MERGE Applications"

        elif intent == "overdue_applications":
            structured_data = await get_overdue_applications(db, officer)
            structured_data["query_type"] = "Overdue Applications"
            
        elif intent == "officer_workload":
            structured_data = await get_officer_workload(db, officer)
            structured_data["query_type"] = "Officer Workload Summary"
            
        elif intent == "field_visits":
            structured_data = await get_unscheduled_visits(db, officer)
            structured_data["query_type"] = "Unscheduled Field Visits"
            
        elif intent == "application_status":
            # Extract application number from current message or chat history
            import re
            app_number = _extract_app_number_from_context(message, chat_history)
            
            if app_number:
                structured_data = await get_application_detail(db, app_number, officer)
                structured_data["query_type"] = "Application Status"
        
        elif intent == "all_surveys_in_jurisdiction":
            # Get all surveys in officer's jurisdiction
            structured_data = await get_all_surveys_in_jurisdiction(db, officer)
            structured_data["query_type"] = "All Surveys in Your Jurisdiction"
        
        elif intent == "survey_detail":
            # Extract survey number from message
            import re
            survey_match = re.search(r'\b\d{1,4}(?:/\d{1,2}[A-Z]?)?\b', message)
            if survey_match:
                survey_no = survey_match.group(0)
                structured_data = await get_survey_detail(db, survey_no, officer)
                structured_data["query_type"] = "Survey Number Details"
        
        elif intent == "survey_owners":
            # Extract survey number from message
            import re
            survey_match = re.search(r'\b\d{1,4}(?:/\d{1,2}[A-Z]?)?\b', message)
            if survey_match:
                survey_no = survey_match.group(0)
                structured_data = await get_survey_owners(db, survey_no, officer)
                structured_data["query_type"] = "Survey Ownership"
        
        elif intent == "next_subdivision":
            # Extract survey number from message
            import re
            survey_match = re.search(r'\b\d{1,4}\b', message)
            if survey_match:
                survey_no = survey_match.group(0)
                structured_data = await get_next_subdivision_number(db, survey_no, officer)
                structured_data["query_type"] = "Next Sub-division Number"
        
        elif intent == "ward_surveys" or intent == "block_surveys":
            # Extract ward and block identifiers from message
            import re
            ward_match = re.search(r'(?:ward\s*)?(\d+)', message, re.IGNORECASE)
            block_match = re.search(r'(?:block\s*)?([A-Z]?\d+)', message, re.IGNORECASE)
            
            if ward_match:
                ward_id = ward_match.group(1)
                block_id = block_match.group(1) if block_match else None
                structured_data = await get_ward_surveys(db, ward_id, block_id, officer)
                structured_data["query_type"] = "Ward Survey Numbers and Sub-divisions"
        
        elif intent == "merge_info":
            # Extract application number from current message or chat history
            app_number = _extract_app_number_from_context(message, chat_history)
            
            if app_number:
                structured_data = await get_merge_application_detail(db, app_number, officer)
            else:
                # Get all active merge applications
                structured_data = await get_merge_application_detail(db, None, officer)
            structured_data["query_type"] = "Merge Application Details"
        
        # Step 4: Get RAG context from ChromaDB — skip if DB data was actually found
        # (avoids FAQ docs contaminating DB answers)
        # Only skip RAG if we have meaningful structured data (found=True and count>0)
        has_db_results = (
            structured_data 
            and structured_data.get("found", True)  # default to True if "found" key missing
            and structured_data.get("count", 0) > 0
        )
        rag_context = get_rag_context(message, language, n_results=5) if not has_db_results else ""
        context_used = len(rag_context) > 0

        # Step 5: Try to build HTML directly from structured data (no LLM needed)
        html_response = build_html_response(structured_data, language)

        if html_response:
            # We have a clean HTML response — skip the LLM entirely
            response_text = html_response
            logger.info("Responded with direct HTML (LLM bypassed)")
        else:
            # Step 6: Fall back to LLM for general / RAG queries
            full_prompt = build_prompt(message, rag_context, structured_data, language, chat_history)
            response_text = await call_llama(full_prompt)

        # Step 7: Calculate response time
        response_time_ms = int((time.time() - start_time) * 1000)
        
        # Step 8: No longer saving to database - chat history managed by client
        logger.info(f"Chat processed successfully in {response_time_ms}ms (history in sessionStorage)")
        
        return {
            "response": response_text,
            "language": language,
            "context_used": context_used,
            "intent": intent,
            "response_time_ms": response_time_ms
        }
        
    except Exception as e:
        logger.error(f"Error in process_chat: {e}", exc_info=True)
        
        # Return error message in appropriate language
        error_messages = {
            "en": "I apologize, but I encountered an error processing your request. Please try again.",
            "ta": "மன்னிக்கவும், உங்கள் கோரிக்கையைச் செயல்படுத்துவதில் பிழை ஏற்பட்டது. மீண்டும் முயற்சிக்கவும்.",
            "tanglish": "Sorry, error ஏற்பட்டது. Please try again."
        }
        
        language = detect_language(message)
        error_msg = error_messages.get(language, error_messages["en"])
        
        return {
            "response": error_msg,
            "language": language,
            "context_used": False,
            "error": str(e),
            "response_time_ms": int((time.time() - start_time) * 1000)
        }


async def process_chat_stream(
    message: str,
    session_id: str,
    officer: OfficerContext,
    db: AsyncSession,
    chat_history: list = None
):
    """
    Process chat message and stream the response back.
    Yields chunks of the response as they are generated.
    """
    start_time = time.time()
    
    try:
        # Step 0: Use provided chat history from client (no DB retrieval)
        if not chat_history:
            chat_history = []
        logger.info(f"=== CHAT STREAM CONTEXT DEBUG ===")
        logger.info(f"Received {len(chat_history)} previous messages from client")
        logger.info(f"Current message: '{message}'")
        if chat_history:
            for i, msg in enumerate(chat_history[-3:]):  # Show last 3
                logger.info(f"  History[{i}]: {msg.get('role')} said: {msg.get('content', '')[:50]}...")
        
        # Step 1: Detect language
        language = detect_language(message)
        logger.info(f"Detected language: {language}")
        
        # Step 2: Parse intent to determine which DB query to run
        intent = parse_intent(message)
        logger.info(f"Parsed intent: {intent}")
        
        # Step 3: Execute structured database queries based on intent
        structured_data = {}
        
        if intent == "pending_applications":
            structured_data = await get_pending_applications(db, officer)
            structured_data["query_type"] = "Pending Applications"

        elif intent == "isd_applications":
            structured_data = await get_officer_applications(db, officer, application_type="ISD")
            structured_data["query_type"] = "ISD Applications"

        elif intent == "nisd_applications":
            structured_data = await get_officer_applications(db, officer, application_type="NISD")
            structured_data["query_type"] = "NISD Applications"

        elif intent == "merge_applications":
            structured_data = await get_officer_applications(db, officer, application_type="MERGE")
            structured_data["query_type"] = "MERGE Applications"

        elif intent == "overdue_applications":
            structured_data = await get_overdue_applications(db, officer)
            structured_data["query_type"] = "Overdue Applications"
            
        elif intent == "officer_workload":
            structured_data = await get_officer_workload(db, officer)
            structured_data["query_type"] = "Officer Workload Summary"
            
        elif intent == "field_visits":
            structured_data = await get_unscheduled_visits(db, officer)
            structured_data["query_type"] = "Unscheduled Field Visits"
            
        elif intent == "application_status":
            # Extract application number from current message or chat history
            app_number = _extract_app_number_from_context(message, chat_history)
            
            if app_number:
                structured_data = await get_application_detail(db, app_number, officer)
                structured_data["query_type"] = "Application Status"
        
        elif intent == "all_surveys_in_jurisdiction":
            # Get all surveys in officer's jurisdiction
            structured_data = await get_all_surveys_in_jurisdiction(db, officer)
            structured_data["query_type"] = "All Surveys in Your Jurisdiction"
        
        elif intent == "survey_detail":
            import re
            survey_match = re.search(r'\b\d{1,4}(?:/\d{1,2}[A-Z]?)?\b', message)
            if survey_match:
                survey_no = survey_match.group(0)
                structured_data = await get_survey_detail(db, survey_no, officer)
                structured_data["query_type"] = "Survey Number Details"
        
        elif intent == "survey_owners":
            import re
            survey_match = re.search(r'\b\d{1,4}(?:/\d{1,2}[A-Z]?)?\b', message)
            if survey_match:
                survey_no = survey_match.group(0)
                structured_data = await get_survey_owners(db, survey_no, officer)
                structured_data["query_type"] = "Survey Ownership"
        
        elif intent == "next_subdivision":
            import re
            survey_match = re.search(r'\b\d{1,4}\b', message)
            if survey_match:
                survey_no = survey_match.group(0)
                structured_data = await get_next_subdivision_number(db, survey_no, officer)
                structured_data["query_type"] = "Next Sub-division Number"
        
        elif intent == "ward_surveys" or intent == "block_surveys":
            # Extract ward and block identifiers from message
            import re
            ward_match = re.search(r'(?:ward\s*)?(\d+)', message, re.IGNORECASE)
            block_match = re.search(r'(?:block\s*)?([A-Z]?\d+)', message, re.IGNORECASE)
            
            if ward_match:
                ward_id = ward_match.group(1)
                block_id = block_match.group(1) if block_match else None
                structured_data = await get_ward_surveys(db, ward_id, block_id, officer)
                structured_data["query_type"] = "Ward Survey Numbers and Sub-divisions"
        
        elif intent == "merge_info":
            # Extract application number from current message or chat history
            app_number = _extract_app_number_from_context(message, chat_history)
            
            if app_number:
                structured_data = await get_merge_application_detail(db, app_number, officer)
            else:
                # Get all active merge applications
                structured_data = await get_merge_application_detail(db, None, officer)
            structured_data["query_type"] = "Merge Application Details"
        
        # Step 4: Get RAG context from ChromaDB — skip if DB data was actually found
        # (avoids FAQ docs contaminating DB answers)
        # Only skip RAG if we have meaningful structured data (found=True and count>0)
        has_db_results = (
            structured_data 
            and structured_data.get("found", True)  # default to True if "found" key missing
            and structured_data.get("count", 0) > 0
        )
        rag_context = get_rag_context(message, language, n_results=5) if not has_db_results else ""

        # Step 5: Try to build HTML directly from structured data (no LLM needed)
        html_response = build_html_response(structured_data, language)

        import json

        if html_response:
            # Send the whole HTML in one SSE chunk — no LLM latency
            logger.info("Responding with direct HTML (LLM bypassed for stream)")
            yield f"data: {json.dumps({'content': html_response})}\n\n".encode('utf-8')
            full_response_text = html_response
        else:
            # Step 6: Build prompt and stream LLM response
            full_prompt = build_prompt(message, rag_context, structured_data, language, chat_history)
            full_response_text = ""

            logger.info("Starting LLM stream...")
            chunk_count = 0

            async for chunk in call_llama_stream(full_prompt):
                chunk_count += 1
                full_response_text += chunk
                yield f"data: {json.dumps({'content': chunk})}\n\n".encode('utf-8')

                if chunk_count % 10 == 0:
                    logger.debug(f"Streamed {chunk_count} chunks, total length: {len(full_response_text)}")

            logger.info(f"Stream complete: {chunk_count} chunks, {len(full_response_text)} chars")
            
        # Step 7: Calculate response time
        response_time_ms = int((time.time() - start_time) * 1000)
        
        # Step 8: No longer saving to database - chat history managed by client
        logger.info(f"Chat processed and streamed successfully in {response_time_ms}ms (history in sessionStorage)")
        
    except Exception as e:
        logger.error(f"Error in process_chat_stream: {e}", exc_info=True)
        import json
        error_messages = {
            "en": "I apologize, but I encountered an error processing your request. Please try again.",
            "ta": "மன்னிக்கவும், உங்கள் கோரிக்கையைச் செயல்படுத்துவதில் பிழை ஏற்பட்டது. மீண்டும் முயற்சிக்கவும்.",
            "tanglish": "Sorry, error ஏற்பட்டது. Please try again."
        }
        language = detect_language(message)
        error_msg = error_messages.get(language, error_messages["en"])
        yield f"data: {json.dumps({'content': error_msg})}\n\n"


async def save_chat_messages(
    db: AsyncSession,
    session_id: str,
    user_message: str,
    assistant_message: str,
    language: str,
    response_time_ms: int
) -> None:
    """
    Save user and assistant messages to database
    
    Args:
        db: Database session
        session_id: Chat session UUID
        user_message: User's message
        assistant_message: Assistant's response
        language: Detected language
        response_time_ms: Response time in milliseconds
    """
    try:
        # Get session
        session_query = select(ChatSession).where(
            ChatSession.id == session_id
        )
        result = await db.execute(session_query)
        session = result.scalar_one_or_none()
        
        if not session:
            logger.error(f"Chat session {session_id} not found")
            return
        
        # Save user message
        user_msg = ChatMessage(
            session_id=session_id,
            role="user",
            content=user_message,
            detected_language=language,
            created_at=datetime.utcnow()
        )
        db.add(user_msg)
        
        # Save assistant message
        assistant_msg = ChatMessage(
            session_id=session_id,
            role="assistant",
            content=assistant_message,
            detected_language=language,
            response_time_ms=response_time_ms,
            created_at=datetime.utcnow()
        )
        db.add(assistant_msg)
        
        # Update session last activity
        session.last_activity = datetime.utcnow()
        
        await db.commit()
        logger.info(f"Saved chat messages for session {session_id}")
        
    except Exception as e:
        logger.error(f"Error saving chat messages: {e}")
        await db.rollback()


async def create_chat_session(
    db: AsyncSession,
    officer_id: str
) -> ChatSession:
    """
    Create a new chat session for an officer
    
    Args:
        db: Database session
        officer_id: Officer UUID
        
    Returns:
        Created ChatSession object
    """
    try:
        import uuid
        
        session = ChatSession(
            officer_id=officer_id,
            session_token=str(uuid.uuid4()),
            started_at=datetime.utcnow(),
            last_activity=datetime.utcnow(),
            is_active=True
        )
        
        db.add(session)
        await db.commit()
        await db.refresh(session)
        
        logger.info(f"Created new chat session: {session.id}")
        return session
        
    except Exception as e:
        logger.error(f"Error creating chat session: {e}")
        await db.rollback()
        raise


async def get_session_history(
    db: AsyncSession,
    session_id: str,
    limit: int = 50
) -> list:
    """
    Get chat history for a session
    
    Args:
        db: Database session
        session_id: Chat session UUID
        limit: Maximum number of messages to return
        
    Returns:
        List of chat messages
    """
    try:
        query = select(ChatMessage).where(
            ChatMessage.session_id == session_id
        ).order_by(ChatMessage.created_at.desc()).limit(limit)
        
        result = await db.execute(query)
        messages = result.scalars().all()
        
        # Reverse to get chronological order
        messages = list(reversed(messages))
        
        return [
            {
                "role": msg.role,
                "content": msg.content,
                "language": msg.detected_language,
                "timestamp": msg.created_at.isoformat()
            }
            for msg in messages
        ]
        
    except Exception as e:
        logger.error(f"Error getting session history: {e}")
        return []


async def get_officer_sessions(
    db: AsyncSession,
    officer_id: str
) -> list:
    """
    Get all chat sessions for an officer
    
    Args:
        db: Database session
        officer_id: Officer UUID
        
    Returns:
        List of chat sessions
    """
    try:
        query = select(ChatSession).where(
            ChatSession.officer_id == officer_id
        ).order_by(ChatSession.last_activity.desc())
        
        result = await db.execute(query)
        sessions = result.scalars().all()
        
        return [
            {
                "session_id": str(session.id),
                "session_token": session.session_token,
                "started_at": session.started_at.isoformat(),
                "last_activity": session.last_activity.isoformat() if session.last_activity else None,
                "is_active": session.is_active
            }
            for session in sessions
        ]
        
    except Exception as e:
        logger.error(f"Error getting officer sessions: {e}")
        return []
