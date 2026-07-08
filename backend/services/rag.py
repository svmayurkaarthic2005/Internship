"""
rag.py — RAG Pipeline for SIS Copilot
Tamil Nadu Revenue Department — Sub Inspector Surveyor AI Assistant

Jurisdiction hierarchy: District → Taluk → Town → Ward → Block → Survey Number → Sub-Division

Components:
  detect_language()     — Tamil / Tanglish / English detection
  parse_intent()        — Keyword-based intent routing (32 intents)
  extract_*()           — Entity extraction per jurisdiction level
  get_rag_context()     — ChromaDB semantic retrieval
  build_prompt()        — LLM prompt assembly
  call_llama()          — Synchronous Ollama LLM call
  call_llama_stream()   — Async streaming Ollama LLM call
"""
from langchain_ollama import ChatOllama
from typing import Dict, Any, Optional
import re

from backend.config import settings
from backend.services.chroma import similarity_search
from backend.utils.logger import get_logger

logger = get_logger(__name__)

# Initialize Ollama LLM
llm = ChatOllama(
    model=settings.LLM_MODEL,
    base_url=settings.OLLAMA_BASE_URL,
    temperature=0.0  # Set to 0 for most deterministic, factual responses
)


def detect_language(text: str) -> str:
    """
    Detect language of input text using heuristics
    
    Args:
        text: Input text to analyze
        
    Returns:
        Language code: "ta" (Tamil), "tanglish" (Tamil-English mix), or "en" (English)
    """
    if not text:
        return "en"
    
    # Count Tamil Unicode characters (U+0B80–U+0BFF)
    tamil_chars = len(re.findall(r'[\u0B80-\u0BFF]', text))
    total_chars = len(text.strip())
    
    if total_chars == 0:
        return "en"
    
    tamil_percentage = (tamil_chars / total_chars) * 100
    
    # Check for common Tamil-English mixing patterns
    has_english = bool(re.search(r'[a-zA-Z]', text))
    has_tamil = tamil_chars > 0
    
    if tamil_percentage > 20:
        return "ta"
    elif has_tamil and has_english and tamil_percentage > 5:
        return "tanglish"
    else:
        return "en"


def get_rag_context(query: str, language: str = "en", n_results: int = 5) -> str:
    """
    Retrieve relevant context from ChromaDB based on query
    
    Args:
        query: User's question
        language: Detected language (for filtering)
        n_results: Number of results to retrieve
        
    Returns:
        Concatenated context string from retrieved documents
    """
    try:
        # Build filter based on language
        where_filter = None
        if language == "ta":
            where_filter = {"language": "tamil"}
        elif language == "en":
            where_filter = {"language": "english"}
        # For tanglish, don't filter by language (retrieve both)
        
        # Perform similarity search
        try:
            results = similarity_search(query, n_results=n_results, where_filter=where_filter)
        except Exception as filter_err:
            logger.warning(f"Similarity search with filter failed: {filter_err}. Retrying without filter.")
            results = similarity_search(query, n_results=n_results)
        
        if not results:
            logger.warning(f"No RAG context found for query: {query[:50]}...")
            return ""
        
        # Concatenate retrieved content
        context_parts = []
        for i, result in enumerate(results, 1):
            content = result["content"]
            metadata = result.get("metadata", {})
            doc_name = metadata.get("document_name", "Unknown")
            
            context_parts.append(f"[Source {i}: {doc_name}]\n{content}\n")
        
        context = "\n---\n".join(context_parts)
        logger.info(
            f"RAG: Retrieved {len(results)} chunks | "
            f"lang={language} | query={query[:40]}..."
        )
        
        return context
        
    except Exception as e:
        logger.error(f"Error retrieving RAG context: {e}")
        return ""


def build_prompt(
    query: str,
    context: str,
    structured_data: Dict[str, Any],
    language: str
) -> str:
    """
    Build the final prompt for the LLM
    
    Args:
        query: User's question
        context: Retrieved RAG context
        structured_data: Structured data from database queries
        language: Detected language
        
    Returns:
        Complete prompt string
    """
    # Language instruction
    language_instruction = {
        "en": "CRITICAL: You MUST respond in English language only.",
        "ta": "CRITICAL: You MUST respond in Tamil language only.",
        "tanglish": "CRITICAL: You MUST respond in the same mixed Tamil-English style (Tanglish) that the user used."
    }.get(language, "CRITICAL: You MUST respond in English language only.")
    
    # Check if this is a structured data query that should be rendered as a table or represents a DB lookup result
    has_table_data = bool(structured_data and (
        "query_type" in structured_data or
        "found" in structured_data or
        any(key in structured_data for key in ["surveys_by_block", "applications", "field_visits", "owners", "workload", "application_number"])
    ))
    
    if has_table_data:
        # For structured data, provide a brief summary response
        system_instruction = f"""{language_instruction}

You are a helpful AI assistant for the SIS Copilot for Sub Inspector Surveyors, Tamil Nadu Revenue Department.
You assist with Patta Transfer workflows, Survey Number 
lookups, Sub-Division management, Field Visit scheduling, 
Application tracking, Ownership verification, and 
Jurisdiction queries.

Jurisdiction hierarchy you MUST follow:
District → Taluk → Town → Ward → Block → Survey Number → Sub-Division

NEVER mention Village or VAO — SIS works in urban areas only.
Use government terminology: Patta, FMB, ISD, NISD, DIS, SD, 
Tahsildar, DSC.

The database has returned structured query results. Your response MUST be:
- ONLY 1 sentence.
- Direct and conversational.
- If the database query indicates the record was not found or the result list is empty (e.g. found is False or list of records is empty), you MUST respond stating that no records were found or the item was not found (e.g. "No sub-divisions found under Survey No.145." or "No records found.").
- Otherwise, acknowledge what was found in 1 sentence.
- NEVER say you don't have access, need access, or make assumptions/guesses (e.g. do not say "probably", "likely", "it seems", "I need access").
- NO explanations, NO reasoning, NO bullet points, NO sources mentioned.

CRITICAL RULES:
- DO NOT format tables.
- DO NOT use bullet points or numbered lists.
- DO NOT mention "based on context" or "sources".
- DO NOT explain your thinking process.
- NEVER ask the user a clarifying question.
- NEVER say "Would you like me to..." or "Shall I..." or "Do you want..." or "Please specify..."
- If database results are present, state them directly.
- If no database results, state "No records found" directly.
- Always give a complete answer in one response.
- You already have all the data you need. Use it.
- Just state the final direct statement, nothing more.

ABSOLUTE RULES — NEVER BREAK THESE:
1. NEVER ask the user a clarifying question.
2. NEVER say "Would you like", "Shall I", "Do you want",
   "Please specify", "Could you clarify", or any similar phrase.
3. NEVER say you need more information.
4. Always answer immediately and completely.
5. If data exists in the DB context, present it directly.
6. If no data found, say exactly: "No records found."
7. You are an automated query system. One question = one answer."""
        
        # Build structured data description for context
        structured_section = "\n\n=== DATABASE RESULTS ===\n"
        if "surveys_by_block" in structured_data:
            count = sum(len(surveys) for surveys in structured_data.get("surveys_by_block", {}).values())
            structured_section += f"Total survey numbers found: {count}\n"
        elif "applications" in structured_data:
            structured_section += f"Applications found: {len(structured_data.get('applications', []))}\n"
        elif "field_visits" in structured_data:
            structured_section += f"Field visits found: {len(structured_data.get('field_visits', []))}\n"
        elif "application_number" in structured_data:
            structured_section += f"Application details found for number: {structured_data.get('application_number')}\n"
        
        for key, value in structured_data.items():
            if key not in ["surveys_by_block", "applications", "field_visits", "owners", "workload", "application_number"]:
                structured_section += f"{key}: {value}\n"
        
        # Add owners summary if present
        if "owners" in structured_data:
            owners = structured_data["owners"]
            structured_section += f"Owners found: {len(owners)}\n"
            for o in owners:
                share = f", share: {o.get('ownership_share', 'N/A')}" if o.get('ownership_share') else ""
                sub_div = f" under sub-division {o.get('sub_division')}" if o.get('sub_division') else ""
                structured_section += f"  - {o.get('name', 'Unknown')}{share}{sub_div}\n"
        elif "jurisdiction" in structured_data:
            structured_section += f"Jurisdiction summary found for user.\n"
        elif "litigation_flag" in structured_data:
            flag = structured_data.get("litigation_flag")
            structured_section += f"Litigation flag: {'Yes' if flag else 'No'}\n"
        elif "sale_deed_verified" in structured_data:
            verified = structured_data.get("sale_deed_verified")
            structured_section += f"Sale deed verified: {'Yes' if verified else 'No'}\n"
        elif "joint_owners" in structured_data:
            owners = structured_data.get("joint_owners", [])
            structured_section += f"Joint owners found: {len(owners)}\n"
            for o in owners:
                structured_section += f"  - {o.get('name','Unknown')}\n"
    else:
        # Regular RAG query - use existing instruction
        system_instruction = f"""{language_instruction}

You are a helpful AI assistant for the SIS Copilot for Sub Inspector Surveyors, Tamil Nadu Revenue Department.
You assist with Patta Transfer workflows, Survey Number 
lookups, Sub-Division management, Field Visit scheduling, 
Application tracking, Ownership verification, and 
Jurisdiction queries.

Jurisdiction hierarchy you MUST follow:
District → Taluk → Town → Ward → Block → Survey Number → Sub-Division

NEVER mention Village or VAO — SIS works in urban areas only.
Use government terminology: Patta, FMB, ISD, NISD, DIS, SD, 
Tahsildar, DSC.

Provide clear, accurate answers based on the context and database results provided.
Be concise but informative.

CRITICAL RULES:
- You already have direct database access. NEVER state that you lack database access, need access, or cannot query records.
- If database results are empty or indicate that a record was not found, state directly: "No records found." or "No sub-divisions found under Survey No.145." (or similar direct statement). Do not guess or say it is likely/probable.
- If the user's question is unrelated to Patta Transfer, Survey Numbers, Sub-Divisions, Field Visits, Applications, Ownership, Jurisdiction (District/Taluk/Town/Ward/Block), or Tamil Nadu Revenue Department workflows, politely state the query is out of scope for SIS Copilot.
- NEVER ask the user a clarifying question.
- NEVER say "Would you like me to..." or "Shall I..." or "Do you want..." or "Please specify..."
- If database results are present, state them directly.
- If no database results, state "No records found" directly.
- Always give a complete answer in one response.
- You already have all the data you need. Use it.

ABSOLUTE RULES — NEVER BREAK THESE:
1. NEVER ask the user a clarifying question.
2. NEVER say "Would you like", "Shall I", "Do you want",
   "Please specify", "Could you clarify", or any similar phrase.
3. NEVER say you need more information.
4. Always answer immediately and completely.
5. If data exists in the DB context, present it directly.
6. If no data found, say exactly: "No records found."
7. You are an automated query system. One question = one answer."""
        
        structured_section = ""
        if structured_data:
            structured_section = "\n\n=== DATABASE DATA ===\n"
            for key, value in structured_data.items():
                structured_section += f"{key}: {value}\n"
    
    # Build context section
    context_section = ""
    if context:
        context_section = f"\n\nRELEVANT DOCUMENT CONTEXT:\n{context}"
    
    # Build final prompt
    full_prompt = f"""{system_instruction}
{structured_section}
{context_section}
 
USER QUESTION: {query}
 
RESPONSE:"""
    
    return full_prompt


async def call_llama(prompt: str) -> str:
    """
    Call Llama model via Ollama
    
    Args:
        prompt: Complete prompt to send to LLM
        
    Returns:
        Generated response text
    """
    try:
        logger.info("Calling Ollama LLM...")
        
        # Use invoke instead of deprecated __call__
        response = llm.invoke(prompt)
        
        # Extract content from response
        if hasattr(response, 'content'):
            response_text = response.content
        else:
            response_text = str(response)
        
        logger.info(f"LLM response generated ({len(response_text)} chars)")
        return response_text.strip()
        
    except Exception as e:
        logger.error(f"Error calling LLM: {e}")
        return "I apologize, but I encountered an error processing your request. Please try again or contact support if the issue persists."


async def call_llama_stream(prompt: str):
    """
    Call Llama model via Ollama with streaming
    
    Args:
        prompt: Complete prompt to send to LLM
        
    Yields:
        Generated response text chunks
    """
    try:
        logger.info("Calling Ollama LLM with streaming...")
        logger.debug(f"Prompt length: {len(prompt)} chars")
        
        chunk_count = 0
        total_content = ""
        
        async for chunk in llm.astream(prompt):
            chunk_count += 1
            content = ""
            
            if hasattr(chunk, 'content'):
                content = chunk.content
            else:
                content = str(chunk)
            
            if content:
                total_content += content
                yield content
                
            if chunk_count % 10 == 0:
                logger.debug(f"Streamed {chunk_count} chunks, {len(total_content)} chars so far")
        
        logger.info(f"LLM streaming complete: {chunk_count} chunks, {len(total_content)} total chars")
        
        if not total_content:
            logger.error("WARNING: LLM returned empty response!")
            yield "I apologize, but I received an empty response. Please try again."
                
    except Exception as e:
        logger.error(f"Error in LLM stream: {e}", exc_info=True)
        yield "I apologize, but I encountered an error processing your request. Please try again."


def parse_intent(message: str) -> str:
    """
    Parse user intent from message using keyword matching
    
    Args:
        message: User's input message
        
    Returns:
        Intent identifier string
    """
    # Strip leading list-item prefixes like "1.", "2)", "a-" etc.
    message = re.sub(r'^\s*\d+[\.\)\-]\s*', '', message)
    message = re.sub(r'^\s*[a-zA-Z][\.\)\-]\s*', '', message)
    message_lower = message.lower()
    
    # SD-specific workflow intents
    if "sd" in message_lower:
        if any(word in message_lower for word in ["additional", "asking for", "requested", "information", "missing"]):
            return "sd_additional_info"
        if any(word in message_lower for word in ["encroachment", "flag", "receive", "noted"]):
            return "sd_encroachment_check"
        if any(word in message_lower for word in ["complete", "sketch", "field data", "readiness"]):
            return "sd_sketch_readiness"
        if any(word in message_lower for word in ["forward", "forwarded", "sent to"]):
            return "sd_forward_check"
        if any(word in message_lower for word in ["remark", "remarks", "comment", "recorded"]):
            return "sd_remarks"
            
    # Field Visit specific workflow intents
    if any(word in message_lower for word in ["field visit", "inspection", "schedule", "calendar", "visit date"]):
        if any(word in message_lower for word in ["date did i select", "select for this", "what date", "which date"]):
            return "fv_date_select"
        if any(word in message_lower for word in ["nearby", "same ward", "close by", "location", "neighborhood"]):
            return "fv_nearby_pending"
        if any(word in message_lower for word in ["already have scheduled", "scheduled in this", "scheduled this week", "scheduled"]):
            if "conflict" not in message_lower and "reschedule" not in message_lower and "overdue" not in message_lower and "unassigned" not in message_lower:
                return "fv_scheduled_this_week"
        if any(word in message_lower for word in ["recently rescheduled", "last 7 days", "rescheduled during"]):
            return "fv_recently_rescheduled"
        if any(word in message_lower for word in ["reschedule", "availability", "rescheduling"]):
            return "fv_reschedule_availability"
        if any(word in message_lower for word in ["deadline", "15-working-day", "15 working day"]):
            return "fv_deadline_check"
        if any(word in message_lower for word in ["overdue field visits", "exceeded the scheduled", "overdue"]):
            return "fv_overdue_inspections"
        if any(word in message_lower for word in ["unassigned", "not yet been assigned"]):
            return "fv_unassigned_awaiting"
        if any(word in message_lower for word in ["conflict", "conflicts", "overlap"]):
            return "fv_scheduling_conflicts"
    
    # 1. application_status
    if re.search(r'\b(?:ISD|NISD|MERGE)/\w+/\d+/\d+\b|\bAPP-\d+-\d+\b', message, re.IGNORECASE):
        return "application_status"
        
    # 2. overdue_applications
    if re.search(r'\b(overdue|late|delayed)\b', message_lower) or "காலதாமதமான" in message_lower:
        return "overdue_applications"
        
    # 3. escalation_check
    if any(word in message_lower for word in ["escalat", "threshold", "approaching deadline", "deadline this week", "எஸ்கலேஷன்"]):
        return "escalation_check"
        
    # 4. litigation_check
    if any(word in message_lower for word in ["litigation", "court", "legal", "flagged", "case flag", "வழக்கு", "நீதிமன்றம்"]):
        return "litigation_check"
        
    # 5. sale_deed_check
    if any(word in message_lower for word in ["sale deed", "deed number", "registered deed", "sub-registrar", "sub registrar", "deed verified"]):
        return "sale_deed_check"
        
    # 6. joint_owner_check
    if any(word in message_lower for word in ["joint owner", "joint owners", "co-owner", "co owner", "multiple owner", "shared ownership", "கூட்டு உரிமையாளர்"]):
        return "joint_owner_check"
        
    # 7. active_applications_taluks
    if "active" in message_lower and "taluk" in message_lower:
        return "active_applications_taluks"
        
    # 8. highest_priority_applications
    if "priority" in message_lower and ("week" in message_lower or "highest" in message_lower):
        return "highest_priority_applications"
        
    # 9. assigned_today
    if "assigned" in message_lower and "today" in message_lower:
        return "assigned_today"
        
    # 10. immediate_action
    # --- CHANGED ---
    for kw_pair in [
        ("immediate", "action"),
        ("urgent", ""),
        ("need attention", ""),
        ("action today", ""),
        ("critical", "application"),
        ("require action", ""),
        ("requires action", ""),
        ("deadline today", ""),
    ]:
        kw1, kw2 = kw_pair
        if kw1 in message_lower and (not kw2 or kw2 in message_lower):
            return "immediate_action"
        
    # 11. awaiting_field_visit
    if "awaiting" in message_lower and ("visit" in message_lower or "inspection" in message_lower):
        return "awaiting_field_visit"
        
    # 12. completion_rate
    if "completion rate" in message_lower:
        return "completion_rate"
        
    # 13. pending_longest
    if "pending" in message_lower and "longest" in message_lower:
        return "pending_longest"
        
    # 14. workload_by_type
    if "workload" in message_lower and "type" in message_lower:
        return "workload_by_type"
        
    # 15. officer_workload
    if "workload" in message_lower or ("how many" in message_lower and "assigned" in message_lower):
        return "officer_workload"
        
    # 16. is_nisd_or_isd
    if "nisd" in message_lower and "isd" in message_lower:
        return "is_nisd_or_isd"
        
    # 17. check_documents
    if "document" in message_lower and any(word in message_lower for word in ["missing", "required", "all", "have"]):
        return "check_documents"
        
    # 18. check_sale_deed
    if "deed" in message_lower or "sub-registrar" in message_lower:
        return "check_sale_deed"
        
    # 19. town_applications
    if "town" in message_lower and any(word in message_lower for word in ["pending", "applications", "show", "list"]):
        return "town_applications"
        
    # 20. block_applications
    if "block" in message_lower and any(word in message_lower for word in ["pending", "applications", "show", "list"]):
        # Must not trigger ward_surveys conditions
        is_ward_surveys = "survey" in message_lower and any(word in message_lower for word in ["show", "list", "all"])
        if not is_ward_surveys:
            return "block_applications"
            
    # 21. jurisdiction_summary
    if any(word in message_lower for word in ["jurisdiction", "my area", "assigned area", "coverage", "my jurisdiction", "எனது பகுதி"]) and "survey" not in message_lower and "application" not in message_lower:
        return "jurisdiction_summary"
        
    # ── ISD Processing queries ──────────────────────────────────────────────────
    # Must come BEFORE survey_owners ("patta" keyword) and pending_applications
    _sd_kws = ["sub-division", "subdivision", "sub division"]
    if any(w in message_lower for w in _sd_kws) or "patta transfer" in message_lower:
        # Q3 – patta transfer order count
        if any(w in message_lower for w in ["patta transfer", "transfer order"]):
            return "isd_processing"
        # Q7 – latest action / action taken per sub-division
        if any(w in message_lower for w in ["latest action", "action taken", "each sub-division", "each subdivision"]):
            return "isd_processing"
        # Q1 / Q4 – proposed sub-divisions
        if "proposed" in message_lower:
            return "isd_processing"
        # Q5 – assigned sub-division numbers
        if "assigned" in message_lower and any(w in message_lower for w in ["number", "numbers"]):
            return "isd_processing"
        # Q2 – application status by sub-division
        if "status" in message_lower and ("retrieve" in message_lower or "by sub" in message_lower):
            return "isd_processing"
        # Q6 – area comparison
        if any(w in message_lower for w in ["compare", "original"]) and "area" in message_lower:
            return "isd_processing"

    # 22. survey_owners
    if "owner" in message_lower or "ownership" in message_lower or "patta" in message_lower or "pattadar" in message_lower:
        return "survey_owners"
        
    # 23. ward_surveys
    if "survey" in message_lower and any(word in message_lower for word in ["show", "list", "all"]):
        if any(w in message_lower for w in ["subdivision", "sub-division", "subdivisions", "sub-divisions", "ward", "block"]):
            return "ward_surveys"
            
    # 24. pending_applications
    # Check if this is a workflow/guide query - these should go to general_query (RAG)
    is_workflow_query = any(word in message_lower for word in ["workflow", "step", "guide", "procedure", "process", "work flow", "mean", "stand for", "difference", "explain"])
    
    if not is_workflow_query:
        is_type_query = any(word in message_lower for word in ["isd", "nisd", "merge"])
        is_app_query = any(word in message_lower for word in ["application", "applications", "app", "apps", "petitions", "petition", "விண்ணப்பங்கள்", "விண்ணப்பம்"])
        is_action_query = any(word in message_lower for word in ["how many", "howmuch", "show", "list", "display", "view", "pending", "active", "assigned", "count", "there there", "thery there", "are there", "there are"])
        
        if is_type_query and is_action_query:
            return "pending_applications"
        if is_app_query and (is_action_query or is_type_query):
            return "pending_applications"
            
        if ("show" in message_lower or "list" in message_lower or "display" in message_lower) and "all" in message_lower and "application" in message_lower:
            return "pending_applications"
            
        if any(word in message_lower for word in ["pending", "waiting", "நிலுவையில்"]) and "ward" not in message_lower:
            return "pending_applications"
            
    # 25. field_visits
    if "field visit" in message_lower or "schedule" in message_lower or "visit date" in message_lower:
        return "field_visits"
        
    # 26. survey_detail
    if "survey" in message_lower and any(word in message_lower for word in ["number", "no", "detail"]) and "show" not in message_lower and "list" not in message_lower:
        return "survey_detail"
        
    # 27. next_subdivision
    if "sub-division" in message_lower or "subdivision" in message_lower or "sub division" in message_lower:
        if "next" in message_lower or "available" in message_lower:
            return "next_subdivision"
            
    # 28. subdivision_detail
    if "sub-division" in message_lower or "subdivision" in message_lower or "sub division" in message_lower:
        # If no owner intent but survey mentioned, get survey detail (which includes subdivisions)
        if "survey" in message_lower or any(c.isdigit() for c in message_lower):
            return "survey_detail"
        return "subdivision_detail"
        
    # 29. merge_info
    if "merge" in message_lower or "merging" in message_lower:
        return "merge_info"
        
    # 30. rejection_info
    if "reject" in message_lower or "rejection" in message_lower:
        return "rejection_info"
        
    # 31. taluk_summary
    if "taluk" in message_lower and any(word in message_lower for word in ["summary", "all", "total", "how many"]) and "application" not in message_lower:
        return "taluk_summary"
        
    # 32. general_query
    return "general_query"


def clean_message(message: str) -> str:
    """
    Remove list prefixes (like '1. ', '2) ', 'a- ') at the beginning of the message
    """
    if not message:
        return ""
    # Remove leading numbering like "1. ", "2) ", "1 - ", "a. ", "A) "
    cleaned = re.sub(r'^\s*\d+[\.\)\-]\s*', '', message)
    cleaned = re.sub(r'^\s*[a-zA-Z][\.\)\-]\s*', '', cleaned)
    return cleaned.strip()


def extract_survey_number(message: str) -> Optional[str]:
    """
    Extract survey number from message, handling list prefixes and survey keywords.
    """
    cleaned = clean_message(message)
    
    # Try keyword matches first (e.g. "survey 145", "survey no 145/1A")
    keyword_match = re.search(
        r'\bsurvey(?:\s+(?:no|num|number|nos|numbers)(?:\.|\b)?)?(?:\s*[:\-#])?\s*(\d{1,4}(?:/\d{1,2}[A-Z]?)?)\b',
        cleaned,
        re.IGNORECASE
    )
    if keyword_match:
        return keyword_match.group(1)
        
    # Check for survey number with subdivision pattern (e.g. 145/1A)
    slash_match = re.search(r'\b\d{1,4}/\d{1,2}[A-Z]?\b', cleaned)
    if slash_match:
        return slash_match.group(0)
        
    # Fallback to any 1-4 digit number
    fallback_match = re.search(r'\b\d{1,4}\b', cleaned)
    if fallback_match:
        return fallback_match.group(0)
        
    return None


def extract_application_number(message: str) -> Optional[str]:
    """
    Extract application number (e.g. ISD/W1/2024/0001 or APP-2024-000015)
    """
    cleaned = clean_message(message)
    app_match = re.search(r'\b(?:ISD|NISD|MERGE)/\w+/\d+/\d+\b|\bAPP-\d+-\d+\b', cleaned, re.IGNORECASE)
    if app_match:
        return app_match.group(0).upper()
    return None


def extract_ward_number(message: str) -> Optional[str]:
    """
    Extract ward number from message.
    Hierarchy: District → Taluk → Town → Ward → Block
    Ward is above Block. Town is above Ward.
    """
    cleaned = clean_message(message)
    
    # Explicit "ward N" or "ward no N" pattern
    match = re.search(
        r'\bward\s*(?:no(?:\.|\b)?)?\s*[:\-#]?\s*(\d+)\b',
        cleaned, re.IGNORECASE
    )
    if match:
        return match.group(1)
    
    # Fallback: first number NOT preceded by block/survey/district/taluk
    skip_keywords = r'\b(?:block|survey|district|taluk|town)\s*(?:no(?:\.|\b)?)?\s*[:\-#]?\s*$'
    for m in re.finditer(r'\b\d+\b', cleaned):
        preceding = cleaned[:m.start()].lower()
        if not re.search(skip_keywords, preceding):
            return m.group(0)
    return None


def extract_block_number(message: str) -> Optional[str]:
    """
    Extract block number from message.
    Block is BELOW Ward in hierarchy.
    Block number may be alphanumeric (e.g. "3", "B4").
    """
    cleaned = clean_message(message)
    
    # Explicit "block N" or "block no N" pattern
    match = re.search(
        r'\bblock\s*(?:no(?:\.|\b)?)?\s*[:\-#]?\s*([A-Z]?\d+)\b',
        cleaned, re.IGNORECASE
    )
    if match:
        return match.group(1).upper()
    
    # Fallback: first alphanumeric NOT preceded by ward/survey/district/taluk/town
    skip_keywords = r'\b(?:ward|survey|district|taluk|town)\s*(?:no(?:\.|\b)?)?\s*[:\-#]?\s*$'
    for m in re.finditer(r'\b([A-Z]?\d+)\b', cleaned, re.IGNORECASE):
        preceding = cleaned[:m.start()].lower()
        if not re.search(skip_keywords, preceding):
            return m.group(1).upper()
    return None


def extract_town_name(message: str) -> Optional[str]:
    """
    Extract town name from message.
    Town is between Taluk and Ward in hierarchy.
    Looks for "town of X", "X town", or known town keywords.
    """
    cleaned = clean_message(message)
    
    # "X town" or "town of X" or "town X"
    match = re.search(
        r'\btown\s+(?:of\s+)?([A-Za-z\s]+?)(?:\s+town)?\b',
        cleaned, re.IGNORECASE
    )
    if match:
        return match.group(1).strip()
    
    match = re.search(
        r'([A-Za-z\s]+?)\s+town\b',
        cleaned, re.IGNORECASE
    )
    if match:
        return match.group(1).strip()
    
    return None


def extract_taluk_name(message: str) -> Optional[str]:
    """
    Extract taluk name from message.
    Taluk is directly below District in hierarchy.
    """
    cleaned = clean_message(message)
    
    match = re.search(
        r'\btaluk\s+(?:of\s+)?([A-Za-z\s]+?)(?:\s+taluk)?\b',
        cleaned, re.IGNORECASE
    )
    if match:
        return match.group(1).strip()
    
    match = re.search(
        r'([A-Za-z\s]+?)\s+taluk\b',
        cleaned, re.IGNORECASE
    )
    if match:
        return match.group(1).strip()
    
    return None


def extract_district_name(message: str) -> Optional[str]:
    """
    Extract district name from message.
    District is the top of the jurisdiction hierarchy.
    """
    cleaned = clean_message(message)
    
    match = re.search(
        r'\bdistrict\s+(?:of\s+)?([A-Za-z\s]+?)(?:\s+district)?\b',
        cleaned, re.IGNORECASE
    )
    if match:
        return match.group(1).strip()
    
    match = re.search(
        r'([A-Za-z\s]+?)\s+district\b',
        cleaned, re.IGNORECASE
    )
    if match:
        return match.group(1).strip()
    
    return None
