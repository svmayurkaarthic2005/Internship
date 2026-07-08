# SIS Chatbot Portal

SIS (Sub Inspector Surveyor) AI Assistant chatbot system for Tamil Nadu.

## Features
- RAG (Retrieval-Augmented Generation) based Q&A for surveyor workflows and documents.
- Fast, secure asynchronous backend using FastAPI and PostgreSQL.
- Modern responsive modular CSS interface.
- Voice inputs and text-to-speech integration.

## Installation
Ensure you have Python 3.11 installed.

1. Install requirements:
   ```bash
   pip install -r requirements.txt
   ```
2. Set up the `.env` file from `.env.example`.
3. Seed the database:
   ```bash
   python backend/seed.py
   ```
4. Start the backend:
   ```bash
   uvicorn backend.main:app --reload
   ```
