"""
PostgreSQL query service for structured data retrieval
"""
from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
from uuid import UUID

from backend.models import (
    Application, SISOfficer, SurveyNumber, SubDivision, 
    Owner, SurveyOwnership, FieldVisit, WorkflowHistory
)
from backend.schemas import OfficerContext
from backend.utils.logger import get_logger

logger = get_logger(__name__)


async def get_officer_applications(
    db: AsyncSession,
    officer: OfficerContext,
    status: Optional[str] = None,
    application_type: Optional[str] = None
) -> Dict[str, Any]:
    """
    Get applications assigned to officer with optional filters
    """
    try:
        query = select(Application).where(
            Application.assigned_officer_id == officer.officer_id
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
    Get overdue applications for officer
    """
    try:
        query = select(Application).where(
            and_(
                Application.assigned_officer_id == officer.officer_id,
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
    Get officer workload summary
    """
    try:
        # Count by application type
        isd_count = await db.execute(
            select(func.count(Application.id)).where(
                and_(
                    Application.assigned_officer_id == officer.officer_id,
                    Application.application_type == "ISD",
                    Application.current_status.in_(["pending", "in_progress"])
                )
            )
        )
        
        nisd_count = await db.execute(
            select(func.count(Application.id)).where(
                and_(
                    Application.assigned_officer_id == officer.officer_id,
                    Application.application_type == "NISD",
                    Application.current_status.in_(["pending", "in_progress"])
                )
            )
        )
        
        merge_count = await db.execute(
            select(func.count(Application.id)).where(
                and_(
                    Application.assigned_officer_id == officer.officer_id,
                    Application.application_type == "MERGE",
                    Application.current_status.in_(["pending", "in_progress"])
                )
            )
        )
        
        overdue_count = await db.execute(
            select(func.count(Application.id)).where(
                and_(
                    Application.assigned_officer_id == officer.officer_id,
                    Application.is_overdue == True
                )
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
    application_number: str
) -> Dict[str, Any]:
    """
    Get detailed information about a specific application
    """
    try:
        query = select(Application).where(
            Application.application_number == application_number
        )
        result = await db.execute(query)
        app = result.scalar_one_or_none()
        
        if not app:
            return {"found": False, "message": f"Application {application_number} not found"}
        
        return {
            "found": True,
            "application_number": app.application_number,
            "type": app.application_type,
            "status": app.current_status,
            "stage": app.current_stage,
            "submission_date": app.submission_date.isoformat(),
            "field_visit_scheduled": app.field_visit_scheduled,
            "field_visit_date": app.field_visit_date.isoformat() if app.field_visit_date else None,
            "is_overdue": app.is_overdue,
            "priority_flag": app.priority_flag,
            "rejection_count": app.rejection_count
        }
    except Exception as e:
        logger.error(f"Error getting application detail: {e}")
        return {"found": False, "error": str(e)}


async def get_survey_detail(
    db: AsyncSession,
    survey_no: str
) -> Dict[str, Any]:
    """
    Get details about a survey number
    """
    try:
        query = select(SurveyNumber).where(
            SurveyNumber.survey_no == survey_no
        )
        result = await db.execute(query)
        survey = result.scalar_one_or_none()
        
        if not survey:
            return {"found": False, "message": f"Survey number {survey_no} not found"}
        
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
    survey_no: str
) -> Dict[str, Any]:
    """
    Get ownership information for a survey number
    """
    try:
        # First get survey
        survey_query = select(SurveyNumber).where(
            SurveyNumber.survey_no == survey_no
        )
        survey_result = await db.execute(survey_query)
        survey = survey_result.scalar_one_or_none()
        
        if not survey:
            return {"found": False, "message": f"Survey number {survey_no} not found"}
        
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
    Get applications awaiting field visit scheduling
    """
    try:
        query = select(Application).where(
            and_(
                Application.assigned_officer_id == officer.officer_id,
                Application.application_type == "ISD",
                Application.field_visit_scheduled == False,
                Application.current_stage == "SIS"
            )
        )
        
        result = await db.execute(query)
        applications = result.scalars().all()
        
        return {
            "count": len(applications),
            "applications": [
                {
                    "application_number": app.application_number,
                    "submission_date": app.submission_date.isoformat(),
                    "days_since_submission": (datetime.now().date() - app.submission_date).days
                }
                for app in applications
            ]
        }
    except Exception as e:
        logger.error(f"Error getting unscheduled visits: {e}")
        return {"count": 0, "applications": [], "error": str(e)}


async def get_next_subdivision_number(
    db: AsyncSession,
    survey_no: str
) -> Dict[str, Any]:
    """
    Get the next available sub-division number for a survey
    """
    try:
        # Get survey
        survey_query = select(SurveyNumber).where(
            SurveyNumber.survey_no == survey_no
        )
        survey_result = await db.execute(survey_query)
        survey = survey_result.scalar_one_or_none()
        
        if not survey:
            return {"found": False, "message": f"Survey number {survey_no} not found"}
        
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
