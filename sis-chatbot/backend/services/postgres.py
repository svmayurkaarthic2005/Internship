"""
PostgreSQL query service for structured data retrieval
"""
from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
from uuid import UUID

from backend.models import (
    Application, SISOfficer, SurveyNumber, SubDivision, 
    Owner, SurveyOwnership, FieldVisit, WorkflowHistory,
    Block, Ward, Town, Taluk, District, OfficerJurisdiction,
    ApplicationSubDivision, Applicant
)
from backend.schemas import OfficerContext
from backend.utils.logger import get_logger

logger = get_logger(__name__)


async def get_jurisdiction_filter(db: AsyncSession, officer: OfficerContext):
    """
    Build jurisdiction filter conditions for queries based on officer's assigned jurisdiction.
    
    Returns a list of SQLAlchemy filter conditions that can be used in queries.
    """
    try:
        # Get officer's jurisdictions
        jurisdiction_query = select(OfficerJurisdiction).where(
            OfficerJurisdiction.officer_id == officer.officer_id
        )
        result = await db.execute(jurisdiction_query)
        jurisdictions = result.scalars().all()
        
        if not jurisdictions:
            logger.warning(f"No jurisdictions found for officer {officer.officer_id}")
            return []
        
        # Build filter conditions based on jurisdiction type
        filters = []
        
        for jurisdiction in jurisdictions:
            if jurisdiction.jurisdiction_type == "district" and jurisdiction.district_id:
                # Officer has entire district - filter by district
                filters.append(District.id == jurisdiction.district_id)
                
            elif jurisdiction.jurisdiction_type == "taluk" and jurisdiction.taluk_id:
                # Officer has entire taluk - filter by taluk
                filters.append(Taluk.id == jurisdiction.taluk_id)
                
            elif jurisdiction.jurisdiction_type == "town" and jurisdiction.town_id:
                # Officer has entire town - filter by town
                filters.append(Town.id == jurisdiction.town_id)
                
            elif jurisdiction.jurisdiction_type == "ward" and jurisdiction.ward_id:
                # Officer has specific ward - filter by ward
                filters.append(Ward.id == jurisdiction.ward_id)
                
            elif jurisdiction.jurisdiction_type == "block" and jurisdiction.block_id:
                # Officer has specific block - filter by block
                filters.append(Block.id == jurisdiction.block_id)
        
        return filters
        
    except Exception as e:
        logger.error(f"Error building jurisdiction filter: {e}")
        return []


async def get_officer_applications(
    db: AsyncSession,
    officer: OfficerContext,
    status: Optional[str] = None,
    application_type: Optional[str] = None
) -> Dict[str, Any]:
    """
    Get applications within officer's jurisdiction with optional filters.
    Applications are filtered by the officer's assigned district/taluk/town/ward/block.
    """
    try:
        # Get jurisdiction filters
        jurisdiction_filters = await get_jurisdiction_filter(db, officer)
        
        if not jurisdiction_filters:
            logger.warning(f"No jurisdiction filters for officer {officer.officer_id}")
            return {"count": 0, "applications": [], "message": "No jurisdiction assigned"}
        
        # Build query with jurisdiction joins
        query = select(Application).join(
            SurveyNumber, Application.survey_number_id == SurveyNumber.id
        ).join(
            Block, SurveyNumber.block_id == Block.id
        ).join(
            Ward, Block.ward_id == Ward.id
        ).join(
            Town, Ward.town_id == Town.id
        ).join(
            Taluk, Town.taluk_id == Taluk.id
        ).join(
            District, Taluk.district_id == District.id
        ).where(
            or_(*jurisdiction_filters)  # Officer can access any of their assigned jurisdictions
        )
        
        if status:
            query = query.where(Application.current_status == status)
        
        if application_type:
            query = query.where(Application.application_type == application_type)
        
        result = await db.execute(query)
        applications = result.scalars().all()
        
        return {
            "count": len(applications),
            "applications": [
                {
                    "application_number": app.application_number,
                    "type": app.application_type,
                    "status": app.current_status,
                    "stage": app.current_stage,
                    "submission_date": app.submission_date.isoformat(),
                    "is_overdue": app.is_overdue
                }
                for app in applications
            ]
        }
    except Exception as e:
        logger.error(f"Error getting officer applications: {e}")
        return {"count": 0, "applications": [], "error": str(e)}


async def get_pending_applications(
    db: AsyncSession,
    officer: OfficerContext
) -> Dict[str, Any]:
    """
    Get pending applications for officer
    """
    return await get_officer_applications(db, officer, status="pending")


async def get_overdue_applications(
    db: AsyncSession,
    officer: OfficerContext
) -> Dict[str, Any]:
    """
    Get overdue applications within officer's jurisdiction
    """
    try:
        # Get jurisdiction filters
        jurisdiction_filters = await get_jurisdiction_filter(db, officer)
        
        if not jurisdiction_filters:
            return {"count": 0, "applications": [], "message": "No jurisdiction assigned"}
        
        query = select(Application).join(
            SurveyNumber, Application.survey_number_id == SurveyNumber.id
        ).join(
            Block, SurveyNumber.block_id == Block.id
        ).join(
            Ward, Block.ward_id == Ward.id
        ).join(
            Town, Ward.town_id == Town.id
        ).join(
            Taluk, Town.taluk_id == Taluk.id
        ).join(
            District, Taluk.district_id == District.id
        ).where(
            and_(
                or_(*jurisdiction_filters),
                Application.is_overdue == True
            )
        )
        
        result = await db.execute(query)
        applications = result.scalars().all()
        
        return {
            "count": len(applications),
            "applications": [
                {
                    "application_number": app.application_number,
                    "type": app.application_type,
                    "submission_date": app.submission_date.isoformat(),
                    "days_overdue": (datetime.now().date() - app.submission_date).days - 15
                }
                for app in applications
            ]
        }
    except Exception as e:
        logger.error(f"Error getting overdue applications: {e}")
        return {"count": 0, "applications": [], "error": str(e)}


async def get_officer_workload(
    db: AsyncSession,
    officer: OfficerContext
) -> Dict[str, Any]:
    """
    Get officer workload summary for their jurisdiction
    """
    try:
        # Get jurisdiction filters
        jurisdiction_filters = await get_jurisdiction_filter(db, officer)
        
        if not jurisdiction_filters:
            return {"total_active": 0, "ISD": 0, "NISD": 0, "MERGE": 0, "overdue": 0, "message": "No jurisdiction assigned"}
        
        # Base query with jurisdiction joins
        base_query = select(func.count(Application.id)).join(
            SurveyNumber, Application.survey_number_id == SurveyNumber.id
        ).join(
            Block, SurveyNumber.block_id == Block.id
        ).join(
            Ward, Block.ward_id == Ward.id
        ).join(
            Town, Ward.town_id == Town.id
        ).join(
            Taluk, Town.taluk_id == Taluk.id
        ).join(
            District, Taluk.district_id == District.id
        ).where(
            or_(*jurisdiction_filters)
        )
        
        # Count by application type
        isd_count = await db.execute(
            base_query.where(
                and_(
                    Application.application_type == "ISD",
                    Application.current_status.in_(["pending", "in_progress"])
                )
            )
        )
        
        nisd_count = await db.execute(
            base_query.where(
                and_(
                    Application.application_type == "NISD",
                    Application.current_status.in_(["pending", "in_progress"])
                )
            )
        )
        
        merge_count = await db.execute(
            base_query.where(
                and_(
                    Application.application_type == "MERGE",
                    Application.current_status.in_(["pending", "in_progress"])
                )
            )
        )
        
        overdue_count = await db.execute(
            base_query.where(
                Application.is_overdue == True
            )
        )
        
        return {
            "total_active": isd_count.scalar() + nisd_count.scalar() + merge_count.scalar(),
            "ISD": isd_count.scalar(),
            "NISD": nisd_count.scalar(),
            "MERGE": merge_count.scalar(),
            "overdue": overdue_count.scalar()
        }
    except Exception as e:
        logger.error(f"Error getting officer workload: {e}")
        return {"total_active": 0, "error": str(e)}


async def get_application_detail(
    db: AsyncSession,
    application_number: str,
    officer: OfficerContext = None
) -> Dict[str, Any]:
    """
    Get detailed information about a specific application including applicant details and field visit status.
    For MERGE applications, also includes subdivision details.
    If officer is provided, verifies they have jurisdiction access.
    """
    try:
        # Base query with applicant and field visits join
        query = select(Application).options(
            selectinload(Application.applicant),
            selectinload(Application.survey_number),
            selectinload(Application.field_visits),
            selectinload(Application.application_sub_divisions).selectinload(ApplicationSubDivision.sub_division)
        ).where(
            Application.application_number == application_number
        )
        
        # If officer provided, verify jurisdiction access
        if officer:
            jurisdiction_filters = await get_jurisdiction_filter(db, officer)
            
            if jurisdiction_filters:
                query = query.join(
                    SurveyNumber, Application.survey_number_id == SurveyNumber.id
                ).join(
                    Block, SurveyNumber.block_id == Block.id
                ).join(
                    Ward, Block.ward_id == Ward.id
                ).join(
                    Town, Ward.town_id == Town.id
                ).join(
                    Taluk, Town.taluk_id == Taluk.id
                ).join(
                    District, Taluk.district_id == District.id
                ).where(
                    or_(*jurisdiction_filters)
                )
        
        result = await db.execute(query)
        app = result.scalar_one_or_none()
        
        if not app:
            return {"found": False, "message": f"Application {application_number} not found or not accessible"}
        
        # Build response with applicant information
        response = {
            "found": True,
            "application_number": app.application_number,
            "type": app.application_type,
            "status": app.current_status,
            "stage": app.current_stage,
            "submission_date": app.submission_date.isoformat(),
            "submission_channel": app.submission_channel,  # CSC, citizen, sub_registrar
            "is_overdue": app.is_overdue,
            "priority_flag": app.priority_flag
        }
        
        # Add applicant information if available
        if app.applicant:
            response["applicant"] = {
                "name": app.applicant.name,
                "mobile": app.applicant.mobile,
                "email": app.applicant.email,
                "address": app.applicant.address
            }
        
        # Add survey number if available
        if app.survey_number:
            response["survey_no"] = app.survey_number.survey_no
        
        # Add sale deed information if available
        if app.sale_deed_number:
            response["sale_deed_number"] = app.sale_deed_number
            response["sale_deed_registered"] = app.sale_deed_registered
        
        # Add declared reason if available
        if app.declared_reason:
            response["declared_reason"] = app.declared_reason
        
        # For MERGE applications, add subdivision information
        if app.application_type == "MERGE" and app.application_sub_divisions:
            subdivisions = []
            total_area = 0
            
            for app_subdiv in app.application_sub_divisions:
                if app_subdiv.sub_division:
                    subdivisions.append({
                        "sub_division_no": app_subdiv.sub_division.sub_division_no,
                        "area_sqm": float(app_subdiv.sub_division.area_sqm),
                        "proposed_sub_division_no": app_subdiv.proposed_sub_division_no,
                        "status": app_subdiv.status
                    })
                    total_area += float(app_subdiv.sub_division.area_sqm)
            
            response["subdivisions_being_merged"] = subdivisions
            response["total_merge_area_sqm"] = total_area
            response["subdivision_count"] = len(subdivisions)
        
        # Add field visit information from FieldVisit table
        if app.field_visits:
            # Get the most recent field visit
            latest_visit = max(app.field_visits, key=lambda v: v.created_at)
            response["field_visit"] = {
                "status": latest_visit.status,
                "scheduled_date": latest_visit.scheduled_date.isoformat() if latest_visit.scheduled_date else None,
                "actual_date": latest_visit.actual_date.isoformat() if latest_visit.actual_date else None,
                "encroachment_found": latest_visit.encroachment_found,
                "area_verified": latest_visit.area_verified
            }
        
        return response
        
    except Exception as e:
        logger.error(f"Error getting application detail: {e}")
        return {"found": False, "error": str(e)}


async def get_survey_detail(
    db: AsyncSession,
    survey_no: str,
    officer: OfficerContext = None
) -> Dict[str, Any]:
    """
    Get details about a survey number including full jurisdiction chain.
    If officer is provided, verifies they have jurisdiction access.
    """
    try:
        # Get survey with all related jurisdiction data
        query = select(
            SurveyNumber,
            Block,
            Ward,
            Town,
            Taluk,
            District
        ).join(
            Block, SurveyNumber.block_id == Block.id
        ).join(
            Ward, Block.ward_id == Ward.id
        ).join(
            Town, Ward.town_id == Town.id
        ).join(
            Taluk, Town.taluk_id == Taluk.id
        ).join(
            District, Taluk.district_id == District.id
        ).where(
            SurveyNumber.survey_no == survey_no
        )
        
        # If officer provided, verify jurisdiction access
        if officer:
            jurisdiction_filters = await get_jurisdiction_filter(db, officer)
            if jurisdiction_filters:
                query = query.where(or_(*jurisdiction_filters))
        
        result = await db.execute(query)
        row = result.first()
        
        if not row:
            return {"found": False, "message": f"Survey number {survey_no} not found or not accessible"}
        
        survey, block, ward, town, taluk, district = row
        
        # Get sub-divisions
        subdiv_query = select(SubDivision).where(
            and_(
                SubDivision.survey_number_id == survey.id,
                SubDivision.status == "active"
            )
        )
        subdiv_result = await db.execute(subdiv_query)
        subdivisions = subdiv_result.scalars().all()
        
        return {
            "found": True,
            "survey_no": survey.survey_no,
            "total_area_sqm": float(survey.total_area_sqm),
            "land_type": survey.land_type,
            "patta_number": survey.patta_number,
            "has_encroachment": survey.has_encroachment,
            "has_litigation": survey.has_litigation,
            "jurisdiction": {
                "district": district.name,
                "taluk": taluk.name,
                "town": town.name,
                "ward": ward.ward_name,
                "block": block.block_name
            },
            "sub_divisions_count": len(subdivisions),
            "sub_divisions": [
                {
                    "sub_division_no": sd.sub_division_no,
                    "area_sqm": float(sd.area_sqm),
                    "status": sd.status
                }
                for sd in subdivisions
            ]
        }
    except Exception as e:
        logger.error(f"Error getting survey detail: {e}")
        return {"found": False, "error": str(e)}


async def get_survey_owners(
    db: AsyncSession,
    survey_no: str,
    officer: OfficerContext = None
) -> Dict[str, Any]:
    """
    Get ownership information for a survey number.
    If officer is provided, verifies they have jurisdiction access.
    """
    try:
        # First get survey with jurisdiction check
        survey_query = select(
            SurveyNumber,
            Block,
            Ward,
            Town,
            Taluk,
            District
        ).join(
            Block, SurveyNumber.block_id == Block.id
        ).join(
            Ward, Block.ward_id == Ward.id
        ).join(
            Town, Ward.town_id == Town.id
        ).join(
            Taluk, Town.taluk_id == Taluk.id
        ).join(
            District, Taluk.district_id == District.id
        ).where(
            SurveyNumber.survey_no == survey_no
        )
        
        # If officer provided, verify jurisdiction access
        if officer:
            jurisdiction_filters = await get_jurisdiction_filter(db, officer)
            if jurisdiction_filters:
                survey_query = survey_query.where(or_(*jurisdiction_filters))
        
        survey_result = await db.execute(survey_query)
        row = survey_result.first()
        
        if not row:
            return {"found": False, "message": f"Survey number {survey_no} not found or not accessible"}
        
        survey = row[0]
        
        # Get ownerships
        ownership_query = select(SurveyOwnership, Owner).join(
            Owner, SurveyOwnership.owner_id == Owner.id
        ).where(
            SurveyOwnership.survey_number_id == survey.id
        )
        
        result = await db.execute(ownership_query)
        ownerships = result.all()
        
        return {
            "found": True,
            "survey_no": survey_no,
            "owners": [
                {
                    "name": owner.name,
                    "name_tamil": owner.name_tamil,
                    "ownership_share": ownership.ownership_share,
                    "ownership_type": ownership.ownership_type,
                    "is_joint_owner": ownership.is_joint_owner
                }
                for ownership, owner in ownerships
            ]
        }
    except Exception as e:
        logger.error(f"Error getting survey owners: {e}")
        return {"found": False, "error": str(e)}


async def get_unscheduled_visits(
    db: AsyncSession,
    officer: OfficerContext
) -> Dict[str, Any]:
    """
    Get applications awaiting field visit scheduling within officer's jurisdiction
    """
    try:
        # Get jurisdiction filters
        jurisdiction_filters = await get_jurisdiction_filter(db, officer)
        
        if not jurisdiction_filters:
            return {"count": 0, "applications": [], "message": "No jurisdiction assigned"}
        
        query = select(Application).options(
            selectinload(Application.survey_number)
        ).join(
            SurveyNumber, Application.survey_number_id == SurveyNumber.id
        ).join(
            Block, SurveyNumber.block_id == Block.id
        ).join(
            Ward, Block.ward_id == Ward.id
        ).join(
            Town, Ward.town_id == Town.id
        ).join(
            Taluk, Town.taluk_id == Taluk.id
        ).join(
            District, Taluk.district_id == District.id
        ).where(
            and_(
                or_(*jurisdiction_filters),
                Application.application_type == "ISD",
                Application.field_visit_scheduled == False,
                Application.current_stage == "SIS"
            )
        )
        
        result = await db.execute(query)
        applications = result.scalars().all()
        
        return {
            "count": len(applications),
            "visits": [
                {
                    "application_number": app.application_number,
                    "survey_no": app.survey_number.survey_no if app.survey_number else "-",
                    "type": app.application_type,
                    "status": app.current_status,
                    "stage": app.current_stage,
                    "submission_date": app.submission_date.isoformat(),
                    "days_since_submission": (datetime.now().date() - app.submission_date).days,
                    "is_overdue": app.is_overdue
                }
                for app in applications
            ]
        }
    except Exception as e:
        logger.error(f"Error getting unscheduled visits: {e}")
        return {"count": 0, "visits": [], "error": str(e)}


async def get_next_subdivision_number(
    db: AsyncSession,
    survey_no: str,
    officer: OfficerContext = None
) -> Dict[str, Any]:
    """
    Get the next available sub-division number for a survey.
    If officer is provided, verifies they have jurisdiction access.
    """
    try:
        # Get survey with jurisdiction check
        survey_query = select(
            SurveyNumber,
            Block,
            Ward,
            Town,
            Taluk,
            District
        ).join(
            Block, SurveyNumber.block_id == Block.id
        ).join(
            Ward, Block.ward_id == Ward.id
        ).join(
            Town, Ward.town_id == Town.id
        ).join(
            Taluk, Town.taluk_id == Taluk.id
        ).join(
            District, Taluk.district_id == District.id
        ).where(
            SurveyNumber.survey_no == survey_no
        )
        
        # If officer provided, verify jurisdiction access
        if officer:
            jurisdiction_filters = await get_jurisdiction_filter(db, officer)
            if jurisdiction_filters:
                survey_query = survey_query.where(or_(*jurisdiction_filters))
        
        survey_result = await db.execute(survey_query)
        row = survey_result.first()
        
        if not row:
            return {"found": False, "message": f"Survey number {survey_no} not found or not accessible"}
        
        survey = row[0]
        
        # Get existing sub-divisions
        subdiv_query = select(SubDivision).where(
            SubDivision.survey_number_id == survey.id
        ).order_by(desc(SubDivision.sub_division_no))
        
        result = await db.execute(subdiv_query)
        subdivisions = result.scalars().all()
        
        if not subdivisions:
            next_no = f"{survey_no}/1"
        else:
            highest = subdivisions[0].sub_division_no
            # Simple logic: extract number and increment
            # This is simplified - real logic would be more complex
            next_no = f"{survey_no}/{len(subdivisions) + 1}"
        
        return {
            "found": True,
            "survey_no": survey_no,
            "existing_count": len(subdivisions),
            "highest_existing": subdivisions[0].sub_division_no if subdivisions else "None",
            "next_available": next_no
        }
    except Exception as e:
        logger.error(f"Error getting next subdivision number: {e}")
        return {"found": False, "error": str(e)}


async def get_ward_surveys(
    db: AsyncSession,
    ward_identifier: str,
    block_identifier: str = None,
    officer: OfficerContext = None
) -> Dict[str, Any]:
    """
    Get all survey numbers and subdivisions within a ward (and optionally a specific block).
    If officer is provided, verifies they have jurisdiction access.
    
    Args:
        db: Database session
        ward_identifier: Ward number or name (e.g., "12", "Ward 12", "5")
        block_identifier: Optional block identifier (e.g., "B1", "Block B1")
        officer: Officer context for jurisdiction validation
        
    Returns:
        Dictionary with survey numbers grouped by block with their subdivisions
    """
    try:
        # Extract ward number from identifier
        import re
        ward_num_match = re.search(r'\d+', ward_identifier)
        ward_num = ward_num_match.group(0) if ward_num_match else ward_identifier
        
        # Build base query
        query = select(
            SurveyNumber,
            Block,
            Ward,
            Town,
            Taluk,
            District
        ).join(
            Block, SurveyNumber.block_id == Block.id
        ).join(
            Ward, Block.ward_id == Ward.id
        ).join(
            Town, Ward.town_id == Town.id
        ).join(
            Taluk, Town.taluk_id == Taluk.id
        ).join(
            District, Taluk.district_id == District.id
        ).where(
            Ward.ward_number == ward_num
        )
        
        # Add block filter if specified
        if block_identifier:
            block_num_match = re.search(r'[A-Z]?\d+', block_identifier.upper())
            block_num = block_num_match.group(0) if block_num_match else block_identifier
            query = query.where(Block.block_number == block_num)
        
        # If officer provided, verify jurisdiction access
        if officer:
            jurisdiction_filters = await get_jurisdiction_filter(db, officer)
            if jurisdiction_filters:
                query = query.where(or_(*jurisdiction_filters))
        
        result = await db.execute(query)
        rows = result.all()
        
        if not rows:
            message = f"No surveys found in Ward {ward_num}"
            if block_identifier:
                message += f", Block {block_identifier}"
            if officer:
                message += " or not accessible in your jurisdiction"
            return {"found": False, "message": message}
        
        # Get first row for jurisdiction info
        _, _, ward, town, taluk, district = rows[0]
        
        # Group surveys by block
        surveys_by_block = {}
        survey_ids = [row[0].id for row in rows]
        
        # Get all subdivisions for these surveys
        subdiv_query = select(SubDivision).where(
            and_(
                SubDivision.survey_number_id.in_(survey_ids),
                SubDivision.status == "active"
            )
        ).order_by(SubDivision.sub_division_no)
        
        subdiv_result = await db.execute(subdiv_query)
        all_subdivisions = subdiv_result.scalars().all()
        
        # Create a mapping of survey_id to subdivisions
        subdiv_map = {}
        for sd in all_subdivisions:
            if sd.survey_number_id not in subdiv_map:
                subdiv_map[sd.survey_number_id] = []
            subdiv_map[sd.survey_number_id].append(sd.sub_division_no)
        
        # Organize data
        for survey, block, _, _, _, _ in rows:
            block_key = block.block_name
            
            if block_key not in surveys_by_block:
                surveys_by_block[block_key] = []
            
            subdivisions = subdiv_map.get(survey.id, [])
            
            surveys_by_block[block_key].append({
                "survey_no": survey.survey_no,
                "area_sqm": float(survey.total_area_sqm),
                "land_type": survey.land_type,
                "patta_number": survey.patta_number,
                "subdivisions": subdivisions,
                "subdivision_count": len(subdivisions)
            })
        
        return {
            "found": True,
            "jurisdiction": {
                "district": district.name,
                "taluk": taluk.name,
                "town": town.name,
                "ward": ward.ward_name,
                "ward_number": ward.ward_number
            },
            "total_surveys": len(rows),
            "surveys_by_block": surveys_by_block
        }
        
    except Exception as e:
        logger.error(f"Error getting ward surveys: {e}")
        return {"found": False, "error": str(e)}



async def get_merge_application_detail(
    db: AsyncSession,
    application_number: str = None,
    officer: OfficerContext = None
) -> Dict[str, Any]:
    """
    Get detailed information about merge applications including survey numbers and areas.
    If application_number is not provided, returns all active merge applications in officer's jurisdiction.
    
    Args:
        db: Database session
        application_number: Optional specific merge application number
        officer: Officer context for jurisdiction validation
        
    Returns:
        Dictionary with merge application details including survey areas
    """
    try:
        # Base query for merge applications
        query = select(
            Application,
            SurveyNumber,
            Block,
            Ward,
            Town,
            Taluk,
            District
        ).join(
            SurveyNumber, Application.survey_number_id == SurveyNumber.id
        ).join(
            Block, SurveyNumber.block_id == Block.id
        ).join(
            Ward, Block.ward_id == Ward.id
        ).join(
            Town, Ward.town_id == Town.id
        ).join(
            Taluk, Town.taluk_id == Taluk.id
        ).join(
            District, Taluk.district_id == District.id
        ).where(
            Application.application_type == "MERGE"
        )
        
        # Filter by specific application number if provided
        if application_number:
            query = query.where(Application.application_number == application_number)
        
        # If officer provided, verify jurisdiction access
        if officer:
            jurisdiction_filters = await get_jurisdiction_filter(db, officer)
            if jurisdiction_filters:
                query = query.where(or_(*jurisdiction_filters))
            
            # Also filter by active status if not searching specific application
            if not application_number:
                query = query.where(
                    Application.current_status.in_(["pending", "in_progress"])
                )
        
        result = await db.execute(query)
        rows = result.all()
        
        if not rows:
            message = f"No merge applications found"
            if application_number:
                message = f"Merge application {application_number} not found or not accessible"
            return {"found": False, "count": 0, "applications": [], "message": message}
        
        # Collect survey IDs and application sub-divisions
        survey_ids = set()
        app_subdiv_map = {}
        
        for app, survey, _, _, _, _, _ in rows:
            survey_ids.add(survey.id)
            if app.id not in app_subdiv_map:
                app_subdiv_map[app.id] = {
                    "app": app,
                    "survey": survey,
                    "subdivisions": []
                }
        
        # Get all sub-divisions involved in these merge applications
        logger.info(f"=== MERGE SUBDIVISION DEBUG ===")
        logger.info(f"Looking for subdivisions for {len(app_subdiv_map)} application(s)")
        logger.info(f"Application IDs: {list(app_subdiv_map.keys())}")
        
        # First check if ApplicationSubDivision records exist at all
        check_query = select(ApplicationSubDivision).where(
            ApplicationSubDivision.application_id.in_(app_subdiv_map.keys())
        )
        check_result = await db.execute(check_query)
        check_app_subdivs = check_result.scalars().all()
        logger.info(f"Found {len(check_app_subdivs)} ApplicationSubDivision records (before join)")
        
        for asd in check_app_subdivs:
            logger.info(f"  ApplicationSubDivision: app_id={asd.application_id}, subdiv_id={asd.sub_division_id}")
        
        # Now try the join query
        subdiv_query = select(
            ApplicationSubDivision,
            SubDivision
        ).join(
            SubDivision, ApplicationSubDivision.sub_division_id == SubDivision.id
        ).where(
            ApplicationSubDivision.application_id.in_(app_subdiv_map.keys())
        )
        
        subdiv_result = await db.execute(subdiv_query)
        app_subdivisions = subdiv_result.all()
        
        logger.info(f"Found {len(app_subdivisions)} ApplicationSubDivision records (after join)")
        
        # Map subdivisions to applications
        for app_subdiv, subdiv in app_subdivisions:
            logger.info(f"  App {app_subdiv.application_id} -> Subdiv {subdiv.sub_division_no} ({subdiv.area_sqm} sq.m)")
            if app_subdiv.application_id in app_subdiv_map:
                app_subdiv_map[app_subdiv.application_id]["subdivisions"].append({
                    "sub_division_no": subdiv.sub_division_no,
                    "area_sqm": float(subdiv.area_sqm),
                    "proposed_sub_division_no": app_subdiv.proposed_sub_division_no,
                    "status": app_subdiv.status
                })
        
        # Log final counts
        for app_id, data in app_subdiv_map.items():
            logger.info(f"Application {data['app'].application_number}: {len(data['subdivisions'])} subdivisions")
        
        # Build response
        applications = []
        for app_data in app_subdiv_map.values():
            app = app_data["app"]
            survey = app_data["survey"]
            subdivisions = app_data["subdivisions"]
            
            # Get jurisdiction for this application
            app_row = next((row for row in rows if row[0].id == app.id), None)
            if app_row:
                _, _, block, ward, town, taluk, district = app_row
                
                total_area = sum(sd["area_sqm"] for sd in subdivisions)
                
                applications.append({
                    "application_number": app.application_number,
                    "status": app.current_status,
                    "stage": app.current_stage,
                    "submission_date": app.submission_date.isoformat(),
                    "survey_no": survey.survey_no,
                    "survey_total_area_sqm": float(survey.total_area_sqm),
                    "subdivisions_being_merged": subdivisions,
                    "subdivision_count": len(subdivisions),
                    "total_merge_area_sqm": total_area,
                    "jurisdiction": {
                        "district": district.name,
                        "taluk": taluk.name,
                        "town": town.name,
                        "ward": ward.ward_name or f"Ward {ward.ward_number}",
                        "block": block.block_name or f"Block {block.block_number}"
                    },
                    "field_visit_scheduled": app.field_visit_scheduled,
                    "field_visit_date": app.field_visit_date.isoformat() if app.field_visit_date else None,
                    "is_overdue": app.is_overdue
                })
        
        return {
            "found": True,
            "count": len(applications),
            "applications": applications,
            "query_type": "Merge Application Details"
        }
        
    except Exception as e:
        logger.error(f"Error getting merge application detail: {e}", exc_info=True)
        return {"found": False, "count": 0, "applications": [], "error": str(e)}


async def get_all_surveys_in_jurisdiction(
    db: AsyncSession,
    officer: OfficerContext
) -> Dict[str, Any]:
    """
    Get all survey numbers within officer's jurisdiction with their subdivisions.
    Returns data formatted for HTML table display.
    
    Args:
        db: Database session
        officer: Officer context with jurisdiction info
        
    Returns:
        Dictionary with surveys and subdivisions in officer's jurisdiction
    """
    try:
        # Get jurisdiction filters
        jurisdiction_filters = await get_jurisdiction_filter(db, officer)
        
        if not jurisdiction_filters:
            return {
                "found": False,
                "count": 0,
                "surveys": [],
                "message": "No jurisdiction assigned"
            }
        
        # Query all surveys in jurisdiction with full geographic hierarchy
        query = select(
            SurveyNumber,
            Block,
            Ward,
            Town,
            Taluk,
            District
        ).join(
            Block, SurveyNumber.block_id == Block.id
        ).join(
            Ward, Block.ward_id == Ward.id
        ).join(
            Town, Ward.town_id == Town.id
        ).join(
            Taluk, Town.taluk_id == Taluk.id
        ).join(
            District, Taluk.district_id == District.id
        ).where(
            or_(*jurisdiction_filters)
        ).order_by(
            District.name,
            Taluk.name,
            Town.name,
            Ward.ward_number,
            Block.block_number,
            SurveyNumber.survey_no
        )
        
        result = await db.execute(query)
        rows = result.all()
        
        if not rows:
            return {
                "found": False,
                "count": 0,
                "surveys": [],
                "message": f"No surveys found in your jurisdiction ({officer.jurisdiction_name})"
            }
        
        # Get all survey IDs
        survey_ids = [row[0].id for row in rows]
        
        # Get all subdivisions for these surveys in one query
        subdiv_query = select(SubDivision).where(
            and_(
                SubDivision.survey_number_id.in_(survey_ids),
                SubDivision.status == "active"
            )
        ).order_by(SubDivision.sub_division_no)
        
        subdiv_result = await db.execute(subdiv_query)
        all_subdivisions = subdiv_result.scalars().all()
        
        # Create a mapping of survey_id to subdivisions
        subdiv_map = {}
        for sd in all_subdivisions:
            if sd.survey_number_id not in subdiv_map:
                subdiv_map[sd.survey_number_id] = []
            subdiv_map[sd.survey_number_id].append(sd.sub_division_no)
        
        # Build survey list with all details
        surveys = []
        for survey, block, ward, town, taluk, district in rows:
            subdivisions = subdiv_map.get(survey.id, [])
            
            surveys.append({
                "survey_no": survey.survey_no,
                "subdivisions": ", ".join(subdivisions) if subdivisions else "-",
                "subdivision_count": len(subdivisions),
                "district": district.name,
                "taluk": taluk.name,
                "town": town.name,
                "ward": ward.ward_name or f"Ward {ward.ward_number}",
                "block": block.block_name or f"Block {block.block_number}",
                "area_sqm": float(survey.total_area_sqm),
                "land_type": survey.land_type or "N/A",
                "patta_number": survey.patta_number or "N/A"
            })
        
        return {
            "found": True,
            "count": len(surveys),
            "surveys": surveys,
            "jurisdiction": {
                "type": officer.jurisdiction_type,
                "name": officer.jurisdiction_name
            }
        }
        
    except Exception as e:
        logger.error(f"Error getting all surveys in jurisdiction: {e}")
        return {
            "found": False,
            "count": 0,
            "surveys": [],
            "error": str(e)
        }
