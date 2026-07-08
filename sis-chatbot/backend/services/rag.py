"""
RAG (Retrieval-Augmented Generation) pipeline for SIS Chatbot
"""
from langchain_ollama import ChatOllama
from typing import Dict, Any
import re

from backend.config import settings
from backend.services.chroma import similarity_search
from backend.utils.logger import get_logger

logger = get_logger(__name__)

# Initialize Ollama LLM
llm = ChatOllama(
    model=settings.LLM_MODEL,
    base_url=settings.OLLAMA_BASE_URL,
    temperature=0.1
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
        logger.info(f"Retrieved {len(results)} context chunks for query")
        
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
    
    # System instruction
    system_instruction = f"""{language_instruction}
    
You are an AI assistant for Sub Inspector Surveyor (SIS) officers of Tamil Nadu.

Your role:
- Answer questions about survey work: ISD, NISD, survey numbers, sub-divisions, field visits, workflow, owners, and workload
- SIS officers handle ONLY field survey work, not revenue collection

Response guidelines:
- Give DIRECT answers with actual data, don't explain what you "would" do
- When asked to "show" or "list" data, present the ACTUAL data immediately
- If structured data is provided, display it directly in your response
- Be concise and factual
- Use specific numbers, dates, and details when available
- Format lists and data clearly for readability
- If you don't know the answer, say so clearly - don't make up information

FORMATTING RULES:
- When displaying tabular data (like survey numbers and subdivisions), format as a proper markdown table
- Example table format:
  | Survey Number | Sub-Division |
  | --- | --- |
  | 45 | 45/1, 45/2, 45/3 |
  | 67 | 67/1A, 67/1B, 67/2 |
  
- For jurisdiction chains, always show the complete hierarchy:
  District → Taluk → Town → Ward → Block
  
- When listing survey subdivisions in a table, put all subdivisions for each survey number in one cell

IMPORTANT: When a user asks "show all X" or "list all Y", you MUST display the actual data from the structured data or context provided. Do NOT explain the process of how to retrieve it."""

    # Build structured data section
    structured_section = ""
    if structured_data:
        structured_section = "\n\nSTRUCTURED DATA FROM DATABASE:\n"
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

USER QUESTION:
{query}

ASSISTANT RESPONSE:"""
    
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
    message_lower = message.lower()
    
    # Intent patterns (order matters - more specific first)
    if any(word in message_lower for word in ["overdue", "late", "delayed", "காலதாமதமான"]):
        return "overdue_applications"
    
    if "survey" in message_lower and "ward" in message_lower and any(word in message_lower for word in ["show", "list", "all", "within"]):
        return "ward_surveys"
    
    if "survey" in message_lower and "block" in message_lower and any(word in message_lower for word in ["show", "list", "all", "within"]):
        return "block_surveys"
    
    if any(word in message_lower for word in ["pending", "waiting", "நிலுவையில்"]) and "ward" not in message_lower:
        return "pending_applications"
    
    if "field visit" in message_lower or "schedule" in message_lower or "visit date" in message_lower:
        return "field_visits"
    
    if "workload" in message_lower or ("how many" in message_lower and "assigned" in message_lower):
        return "officer_workload"
    
    if "survey" in message_lower and any(word in message_lower for word in ["number", "no", "detail"]):
        return "survey_detail"
    
    if "owner" in message_lower:
        return "survey_owners"
    
    if "status" in message_lower and any(word in message_lower for word in ["application", "app"]):
        return "application_status"
    
    if "sub-division" in message_lower or "subdivision" in message_lower:
        if "next" in message_lower or "available" in message_lower:
            return "next_subdivision"
        return "subdivision_detail"
    
    if "merge" in message_lower or "merging" in message_lower:
        return "merge_info"
    
    if "reject" in message_lower or "rejection" in message_lower:
        return "rejection_info"
    
    # Default: no specific intent, use only RAG
    return "general_query"
