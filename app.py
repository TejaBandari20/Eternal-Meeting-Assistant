import os
import math
import json
import sqlite3
import logging
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
import httpx
from fastapi import FastAPI, HTTPException, Depends, Query, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import google.generativeai as genai
from dotenv import load_dotenv

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("eternal-backend")

# Load environment variables
load_dotenv()

app = FastAPI(
    title="Eternal Meeting Assistant API",
    description="Backend API for Eternal Meeting Assistant, managing meeting context, memories, web crawling, and agenda generation.",
    version="1.0.0"
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_PATH = "memento.db"

# Initialize Gemini & OpenRouter
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "google/gemini-2.5-flash")
OPENROUTER_EMBEDDING_MODEL = os.getenv("OPENROUTER_EMBEDDING_MODEL", "openai/text-embedding-3-small")

if OPENROUTER_API_KEY:
    logger.info(f"OpenRouter configured successfully. Model: {OPENROUTER_MODEL}, Embeddings: {OPENROUTER_EMBEDDING_MODEL}")
elif GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
    logger.info("Gemini API configured successfully.")
else:
    logger.warning("No API keys found. LLM features will run in mock/fallback mode.")

# ─────────────────────────────────────────────────────────────
#  Database Models & Schema Initialization
# ─────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # 1. Meetings Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS meetings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        meeting_date TEXT NOT NULL,
        transcript TEXT,
        summary TEXT,
        agenda TEXT,
        research_url TEXT,
        research_summary TEXT,
        research_markdown TEXT,
        status TEXT DEFAULT 'upcoming', -- 'upcoming', 'completed'
        created_at TEXT NOT NULL
    )
    """)

    # 2. Memories Table (Long-term Memento storage)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS memories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        meeting_id INTEGER,
        content TEXT NOT NULL,
        category TEXT DEFAULT 'general', -- 'general', 'project', 'technical', 'stakeholder'
        embedding TEXT, -- JSON stringified array of floats
        created_at TEXT NOT NULL,
        FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE SET NULL
    )
    """)

    # 3. Action Items Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS action_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        meeting_id INTEGER,
        description TEXT NOT NULL,
        assigned_to TEXT DEFAULT 'Unassigned',
        due_date TEXT,
        status TEXT DEFAULT 'pending', -- 'pending', 'completed'
        created_at TEXT NOT NULL,
        FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE SET NULL
    )
    """)

    # 4. Stakeholders Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS stakeholders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        role TEXT,
        email TEXT,
        preferences TEXT, -- General style preferences
        notes TEXT,
        created_at TEXT NOT NULL
    )
    """)
    
    conn.commit()
    conn.close()
    logger.info("Database initialized successfully.")

# Run database setup
init_db()

# Seed default mock data if database is empty
def seed_mock_data():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Check if stakeholders are empty
    cursor.execute("SELECT COUNT(*) FROM stakeholders")
    if cursor.fetchone()[0] == 0:
        now = datetime.now(timezone.utc).isoformat()
        
        # Seed Stakeholders
        stakeholders = [
            ("Sarah Jenkins", "VP of Product", "sarah.j@company.com", "Prefers high-level strategic outcomes. Hates getting bogged down in low-level tech details during general syncs. Highly values timeline transparency.", "Met with her at TechCorp. She mentioned her main goal for Q3 is the mobile application launch."),
            ("David Chen", "Lead Architect", "david.c@company.com", "Very detail-oriented. Always asks about scalability, database queries, and system security. Prefers technical block diagrams over slides.", "Enjoys green tea. Has a strong preference for PostgreSQL over MongoDB for structured financial data."),
            ("Marcus Aurelius", "Managing Director", "marcus.a@company.com", "Extremely concise. Expects 3-bullet summaries. Focuses strictly on budget, ROI, and clear action items.", "Prefers morning meetings. Often asks: 'What is the absolute blocker here?'")
        ]
        cursor.executemany(
            "INSERT INTO stakeholders (name, role, email, preferences, notes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [(s[0], s[1], s[2], s[3], s[4], now) for s in stakeholders]
        )
        
        # Seed Memories
        memories = [
            (None, "Decision made to postpone the Kubernetes migration until after the Q3 product launch to minimize downtime risks.", "technical", now),
            (None, "Sarah Jenkins prefers all project reports to have a visual dashboard. She requested this during the June check-in.", "stakeholder", now),
            (None, "API latency issue was traced back to N+1 queries in the dashboard retrieval service. David Chen proposed adding a Redis cache layer.", "technical", now),
            (None, "Budget for external design agency was approved up to $15,000 by Marcus Aurelius.", "project", now)
        ]
        cursor.executemany(
            "INSERT INTO memories (meeting_id, content, category, created_at) VALUES (?, ?, ?, ?)",
            [(m[0], m[1], m[2], m[3]) for m in memories]
        )
        
        # Seed past meeting
        cursor.execute("""
        INSERT INTO meetings (title, description, meeting_date, transcript, summary, agenda, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            "Q3 Product Strategy Sync",
            "Aligning on timeline and design deliverables for the upcoming Q3 release.",
            (datetime.now(timezone.utc).replace(hour=10, minute=0)).isoformat(),
            "Sarah Jenkins: Welcome everyone. Today we need to agree on our Q3 release roadmap. David, are we ready with the API architecture?\nDavid Chen: The core services are ready, but we need to resolve the database latency first. I suggest caching. Also, we need to decide on our database migration strategy.\nSarah: Let's focus on user-facing features first. Marcus, what's our budget limit?\nMarcus Aurelius: Budget is locked. We have $15k max for the external agency. What's the main blocker?\nDavid: The latency. If we caching, it's fine. I will set up Redis this week.\nSarah: Great. David will handle Redis caching by next Friday. Marcus will approve the design contract.",
            "The team discussed the Q3 product strategy. Major decisions include: 1) Postponing the database/Kubernetes major overhaul to focus on latency fixes. 2) David Chen will set up a Redis cache to address the latency bottleneck. 3) Marcus Aurelius approved $15k for the external agency. 4) The next launch is set for mid-August.",
            "1. Budget and Agency approvals\n2. Q3 Roadmap review\n3. Architecture discussion",
            "completed",
            now
        ))
        
        # Get the meeting id of the newly inserted past meeting
        past_meeting_id = cursor.lastrowid
        
        # Add Action Items
        action_items = [
            (past_meeting_id, "Set up Redis caching to resolve dashboard API latency.", "David Chen", "2026-07-05", "pending", now),
            (past_meeting_id, "Approve and execute contract with external design agency.", "Marcus Aurelius", "2026-06-30", "completed", now),
            (past_meeting_id, "Prepare draft wireframes for mobile checkout flow.", "Sarah Jenkins", "2026-07-10", "pending", now)
        ]
        cursor.executemany(
            "INSERT INTO action_items (meeting_id, description, assigned_to, due_date, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [(ai[0], ai[1], ai[2], ai[3], ai[4], ai[5]) for ai in action_items]
        )
        
        # Seed an upcoming meeting
        cursor.execute("""
        INSERT INTO meetings (title, description, meeting_date, research_url, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """, (
            "Project Eternal Kickoff & Tech Stack Review",
            "Initial setup meeting to review technologies, calendar integrations, and database structure. We will discuss integrating Firecrawl and Gemini.",
            (datetime.utcnow().replace(hour=14, minute=0)).isoformat(),
            "https://docs.firecrawl.dev",
            "upcoming",
            now
        ))
        
        conn.commit()
    conn.close()

seed_mock_data()

# ─────────────────────────────────────────────────────────────
#  Pydantic Schemas
# ─────────────────────────────────────────────────────────────

class MeetingCreate(BaseModel):
    title: str
    description: Optional[str] = None
    meeting_date: str
    research_url: Optional[str] = None
    status: Optional[str] = "upcoming"

class MeetingUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    meeting_date: Optional[str] = None
    transcript: Optional[str] = None
    summary: Optional[str] = None
    agenda: Optional[str] = None
    research_url: Optional[str] = None
    research_summary: Optional[str] = None
    research_markdown: Optional[str] = None
    status: Optional[str] = None

class MemoryCreate(BaseModel):
    meeting_id: Optional[int] = None
    content: str
    category: Optional[str] = "general"

class ActionItemCreate(BaseModel):
    meeting_id: Optional[int] = None
    description: str
    assigned_to: Optional[str] = "Unassigned"
    due_date: Optional[str] = None
    status: Optional[str] = "pending"

class ActionItemUpdate(BaseModel):
    description: Optional[str] = None
    assigned_to: Optional[str] = None
    due_date: Optional[str] = None
    status: Optional[str] = None

class StakeholderCreate(BaseModel):
    name: str
    role: Optional[str] = None
    email: Optional[str] = None
    preferences: Optional[str] = None
    notes: Optional[str] = None

# ─────────────────────────────────────────────────────────────
#  Helper Functions: Gemini & Firecrawl Interactions
# ─────────────────────────────────────────────────────────────

def get_gemini_response(prompt: str, system_instruction: Optional[str] = None) -> str:
    """Wrapper to interact with OpenRouter or Gemini safety-checked and fallback-equipped."""
    if OPENROUTER_API_KEY:
        try:
            headers = {
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "HTTP-Referer": "http://localhost:8000",
                "X-OpenRouter-Title": "Eternal Meeting Assistant",
                "Content-Type": "application/json"
            }
            messages = []
            if system_instruction:
                messages.append({"role": "system", "content": system_instruction})
            messages.append({"role": "user", "content": prompt})
            
            payload = {
                "model": OPENROUTER_MODEL,
                "messages": messages
            }
            
            with httpx.Client(timeout=45.0) as client:
                res = client.post("https://openrouter.ai/api/v1/chat/completions", json=payload, headers=headers)
                if res.status_code == 200:
                    data = res.json()
                    choices = data.get("choices", [])
                    if choices:
                        return choices[0].get("message", {}).get("content", "")
                    return f"[Error: OpenRouter returned empty choices: {res.text}]"
                else:
                    return f"[Error: OpenRouter API HTTP {res.status_code}: {res.text}]"
        except Exception as e:
            logger.error(f"Error calling OpenRouter: {e}")
            return f"[Error generating response via OpenRouter: {str(e)}]"
            
    elif GEMINI_API_KEY:
        try:
            model_name = "gemini-1.5-flash"
            if system_instruction:
                model = genai.GenerativeModel(
                    model_name=model_name,
                    system_instruction=system_instruction
                )
            else:
                model = genai.GenerativeModel(model_name=model_name)
                
            response = model.generate_content(prompt)
            return response.text
        except Exception as e:
            logger.error(f"Error calling Gemini: {e}")
            return f"[Error generating response via Gemini: {str(e)}]"
            
    else:
        logger.warning("No API Key - returning mock AI text.")
        return f"[Mock AI response to: '{prompt[:40]}...']\nThis is a mock AI response since the OpenRouter/Gemini API key was not configured or is currently unavailable."

def get_gemini_embedding(text: str) -> Optional[List[float]]:
    """Generate text embeddings via OpenRouter or Gemini."""
    if OPENROUTER_API_KEY:
        try:
            headers = {
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json"
            }
            payload = {
                "model": OPENROUTER_EMBEDDING_MODEL,
                "input": text
            }
            with httpx.Client(timeout=15.0) as client:
                res = client.post("https://openrouter.ai/api/v1/embeddings", json=payload, headers=headers)
                if res.status_code == 200:
                    data = res.json()
                    emb_list = data.get("data", [])
                    if emb_list:
                        return emb_list[0].get("embedding")
                logger.error(f"OpenRouter embedding failed: {res.text}")
                return None
        except Exception as e:
            logger.error(f"Error calling OpenRouter embedding: {e}")
            return None
            
    elif GEMINI_API_KEY:
        try:
            result = genai.embed_content(
                model="models/text-embedding-004",
                content=text
            )
            return result['embedding']
        except Exception as e:
            logger.error(f"Error generating Gemini embedding: {e}")
            return None
    return None

async def crawl_url_with_firecrawl(url: str) -> Dict[str, Any]:
    """Crawl a URL using Firecrawl API."""
    firecrawl_key = os.getenv("FIRECRAWL_API_KEY")
    if not firecrawl_key:
        logger.warning("No Firecrawl Key. Simulating crawl.")
        return {
            "success": True,
            "markdown": f"# Simulated Crawl of {url}\n\nThis is simulated scraped content from {url} because no Firecrawl API Key was specified. In production, Firecrawl will extract clean markdown from this website.",
            "title": "Mock Website Title",
            "description": "Mock website description."
        }
        
    url = url.strip()
    logger.info(f"Crawling URL: {url} via Firecrawl...")
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            # Firecrawl V1 API has a scrape endpoint
            scrape_url = "https://api.firecrawl.dev/v1/scrape"
            headers = {
                "Authorization": f"Bearer {firecrawl_key}",
                "Content-Type": "application/json"
            }
            payload = {
                "url": url,
                "formats": ["markdown"]
            }
            
            response = await client.post(scrape_url, json=payload, headers=headers)
            
            if response.status_code == 200:
                data = response.json()
                if data.get("success"):
                    metadata = data.get("data", {}).get("metadata", {})
                    return {
                        "success": True,
                        "markdown": data.get("data", {}).get("markdown", "No content found."),
                        "title": metadata.get("title", "No Title"),
                        "description": metadata.get("description", "No Description"),
                    }
                else:
                    return {"success": False, "error": data.get("error", "Unknown Firecrawl error.")}
            else:
                return {"success": False, "error": f"HTTP {response.status_code}: {response.text}"}
    except Exception as e:
        logger.error(f"Firecrawl scrape failed: {e}")
        return {"success": False, "error": str(e)}

# ─────────────────────────────────────────────────────────────
#  API Endpoints: Meetings
# ─────────────────────────────────────────────────────────────

@app.get("/api/meetings")
def get_meetings(conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM meetings ORDER BY meeting_date ASC")
    meetings = [dict(row) for row in cursor.fetchall()]
    return meetings

@app.get("/api/meetings/{meeting_id}")
def get_meeting(meeting_id: int, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,))
    meeting = cursor.fetchone()
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found")
    
    meeting_dict = dict(meeting)
    
    # Include related action items
    cursor.execute("SELECT * FROM action_items WHERE meeting_id = ?", (meeting_id,))
    meeting_dict["action_items"] = [dict(row) for row in cursor.fetchall()]
    
    # Include related memories
    cursor.execute("SELECT * FROM memories WHERE meeting_id = ?", (meeting_id,))
    meeting_dict["memories"] = [dict(row) for row in cursor.fetchall()]
    
    return meeting_dict

@app.post("/api/meetings")
def create_meeting(meeting: MeetingCreate, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    now = datetime.now(timezone.utc).isoformat()
    cursor.execute("""
    INSERT INTO meetings (title, description, meeting_date, research_url, status, created_at)
    VALUES (?, ?, ?, ?, ?, ?)
    """, (meeting.title, meeting.description, meeting.meeting_date, meeting.research_url, meeting.status, now))
    conn.commit()
    new_id = cursor.lastrowid
    return {"id": new_id, "message": "Meeting created successfully"}

@app.put("/api/meetings/{meeting_id}")
def update_meeting(meeting_id: int, meeting: MeetingUpdate, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM meetings WHERE id = ?", (meeting_id,))
    if not cursor.fetchone():
        raise HTTPException(status_code=404, detail="Meeting not found")
        
    update_data = meeting.model_dump(exclude_unset=True)
    if not update_data:
        return {"message": "No changes requested"}
        
    fields = []
    values = []
    for k, v in update_data.items():
        fields.append(f"{k} = ?")
        values.append(v)
        
    values.append(meeting_id)
    query = f"UPDATE meetings SET {', '.join(fields)} WHERE id = ?"
    cursor.execute(query, tuple(values))
    conn.commit()
    return {"message": "Meeting updated successfully"}

@app.delete("/api/meetings/{meeting_id}")
def delete_meeting(meeting_id: int, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM meetings WHERE id = ?", (meeting_id,))
    if not cursor.fetchone():
        raise HTTPException(status_code=404, detail="Meeting not found")
    
    # Delete associated action items & memories
    cursor.execute("DELETE FROM action_items WHERE meeting_id = ?", (meeting_id,))
    cursor.execute("UPDATE memories SET meeting_id = NULL WHERE meeting_id = ?", (meeting_id,))
    cursor.execute("DELETE FROM meetings WHERE id = ?", (meeting_id,))
    conn.commit()
    return {"message": "Meeting and dependencies deleted successfully"}

# ─────────────────────────────────────────────────────────────
#  API Endpoints: Memento Memories
# ─────────────────────────────────────────────────────────────

@app.post("/api/memories")
def create_memory(memory: MemoryCreate, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    now = datetime.now(timezone.utc).isoformat()
    
    # Generate embedding for memory content
    emb = get_gemini_embedding(memory.content)
    emb_json = json.dumps(emb) if emb else None
    
    cursor.execute("""
    INSERT INTO memories (meeting_id, content, category, embedding, created_at)
    VALUES (?, ?, ?, ?, ?)
    """, (memory.meeting_id, memory.content, memory.category, emb_json, now))
    conn.commit()
    new_id = cursor.lastrowid
    
    # Optional integration with Mem0 Cloud if configured
    mem0_key = os.getenv("MEM0_API_KEY")
    if mem0_key:
        try:
            # Try to push to Mem0 as well
            # Using simple requests to Mem0 REST API to avoid package issues
            headers = {"Authorization": f"Token {mem0_key}", "Content-Type": "application/json"}
            payload = {"messages": [{"role": "user", "content": memory.content}], "user_id": "eternal_default_user"}
            httpx.post("https://api.mem0.ai/v1/memories/", json=payload, headers=headers)
            logger.info("Successfully mirrored memory to Mem0 Cloud.")
        except Exception as e:
            logger.warning(f"Failed to mirror memory to Mem0: {e}")
            
    return {"id": new_id, "message": "Memory added to Memento"}

@app.get("/api/memories/search")
def search_memories(query: Optional[str] = Query(None), limit: int = 5, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    
    if not query or not query.strip():
        # Return recent memories when query is empty
        cursor.execute("SELECT id, meeting_id, content, category, created_at FROM memories ORDER BY created_at DESC LIMIT ?", (limit,))
        return [dict(row) for row in cursor.fetchall()]
        
    # Fetch all memories
    cursor.execute("SELECT id, meeting_id, content, category, embedding, created_at FROM memories")
    rows = cursor.fetchall()
    
    query_emb = get_gemini_embedding(query)
    results = []
    
    if query_emb:
        # Calculate cosine similarity using embeddings
        for row in rows:
            row_dict = dict(row)
            emb_str = row_dict.pop("embedding")
            similarity = 0.0
            
            if emb_str:
                try:
                    emb = json.loads(emb_str)
                    # Dot product
                    dot_product = sum(a * b for a, b in zip(query_emb, emb))
                    norm_a = math.sqrt(sum(a * a for a in query_emb))
                    norm_b = math.sqrt(sum(b * b for b in emb))
                    if norm_a > 0 and norm_b > 0:
                        similarity = dot_product / (norm_a * norm_b)
                except Exception as e:
                    logger.error(f"Error parsing embedding for memory {row_dict['id']}: {e}")
            
            row_dict["score"] = similarity
            results.append(row_dict)
            
        # Sort by similarity score descending
        results.sort(key=lambda x: x["score"], reverse=True)
    else:
        # Fallback to simple keyword search with LIKE
        cursor.execute(
            "SELECT id, meeting_id, content, category, created_at FROM memories WHERE content LIKE ? OR category LIKE ?",
            (f"%{query}%", f"%{query}%")
        )
        for row in cursor.fetchall():
            row_dict = dict(row)
            row_dict["score"] = 1.0  # default score for exact matches
            results.append(row_dict)
            
    return results[:limit]

@app.delete("/api/memories/{memory_id}")
def delete_memory(memory_id: int, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM memories WHERE id = ?", (memory_id,))
    if not cursor.fetchone():
        raise HTTPException(status_code=404, detail="Memory not found")
    cursor.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
    conn.commit()
    return {"message": "Memory deleted"}

# ─────────────────────────────────────────────────────────────
#  API Endpoints: Action Items
# ─────────────────────────────────────────────────────────────

@app.get("/api/action-items")
def get_action_items(status: Optional[str] = None, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    if status:
        cursor.execute("""
        SELECT ai.*, m.title as meeting_title 
        FROM action_items ai
        LEFT JOIN meetings m ON ai.meeting_id = m.id
        WHERE ai.status = ? 
        ORDER BY ai.due_date ASC
        """, (status,))
    else:
        cursor.execute("""
        SELECT ai.*, m.title as meeting_title 
        FROM action_items ai
        LEFT JOIN meetings m ON ai.meeting_id = m.id
        ORDER BY ai.status DESC, ai.due_date ASC
        """)
    return [dict(row) for row in cursor.fetchall()]

@app.post("/api/action-items")
def create_action_item(item: ActionItemCreate, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    now = datetime.now(timezone.utc).isoformat()
    cursor.execute("""
    INSERT INTO action_items (meeting_id, description, assigned_to, due_date, status, created_at)
    VALUES (?, ?, ?, ?, ?, ?)
    """, (item.meeting_id, item.description, item.assigned_to, item.due_date, item.status, now))
    conn.commit()
    new_id = cursor.lastrowid
    return {"id": new_id, "message": "Action item created successfully"}

@app.put("/api/action-items/{item_id}")
def update_action_item(item_id: int, item: ActionItemUpdate, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM action_items WHERE id = ?", (item_id,))
    if not cursor.fetchone():
        raise HTTPException(status_code=404, detail="Action item not found")
        
    update_data = item.model_dump(exclude_unset=True)
    if not update_data:
        return {"message": "No changes requested"}
        
    fields = []
    values = []
    for k, v in update_data.items():
        fields.append(f"{k} = ?")
        values.append(v)
        
    values.append(item_id)
    query = f"UPDATE action_items SET {', '.join(fields)} WHERE id = ?"
    cursor.execute(query, tuple(values))
    conn.commit()
    return {"message": "Action item updated successfully"}

@app.delete("/api/action-items/{item_id}")
def delete_action_item(item_id: int, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM action_items WHERE id = ?", (item_id,))
    if not cursor.fetchone():
        raise HTTPException(status_code=404, detail="Action item not found")
    cursor.execute("DELETE FROM action_items WHERE id = ?", (item_id,))
    conn.commit()
    return {"message": "Action item deleted"}

# ─────────────────────────────────────────────────────────────
#  API Endpoints: Stakeholders
# ─────────────────────────────────────────────────────────────

@app.get("/api/stakeholders")
def get_stakeholders(conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM stakeholders ORDER BY name ASC")
    return [dict(row) for row in cursor.fetchall()]

@app.post("/api/stakeholders")
def create_stakeholder(st: StakeholderCreate, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    now = datetime.now(timezone.utc).isoformat()
    try:
        cursor.execute("""
        INSERT INTO stakeholders (name, role, email, preferences, notes, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """, (st.name, st.role, st.email, st.preferences, st.notes, now))
        conn.commit()
        return {"id": cursor.lastrowid, "message": "Stakeholder created"}
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="Stakeholder name already exists")

@app.put("/api/stakeholders/{st_id}")
def update_stakeholder(st_id: int, st: StakeholderCreate, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM stakeholders WHERE id = ?", (st_id,))
    if not cursor.fetchone():
        raise HTTPException(status_code=404, detail="Stakeholder not found")
        
    cursor.execute("""
    UPDATE stakeholders SET name = ?, role = ?, email = ?, preferences = ?, notes = ?
    WHERE id = ?
    """, (st.name, st.role, st.email, st.preferences, st.notes, st_id))
    conn.commit()
    return {"message": "Stakeholder updated"}

@app.delete("/api/stakeholders/{st_id}")
def delete_stakeholder(st_id: int, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM stakeholders WHERE id = ?", (st_id,))
    if not cursor.fetchone():
        raise HTTPException(status_code=404, detail="Stakeholder not found")
    cursor.execute("DELETE FROM stakeholders WHERE id = ?", (st_id,))
    conn.commit()
    return {"message": "Stakeholder deleted"}

# ─────────────────────────────────────────────────────────────
#  API Endpoints: Research & Firecrawl Playgrounds
# ─────────────────────────────────────────────────────────────

class CrawlRequest(BaseModel):
    url: str

@app.post("/api/research/crawl")
async def run_crawl(req: CrawlRequest):
    result = await crawl_url_with_firecrawl(req.url)
    if not result.get("success"):
        raise HTTPException(status_code=500, detail=result.get("error", "Crawl failed"))
        
    # Analyze using Gemini to get key meeting-relevant findings
    markdown_content = result["markdown"]
    system_prompt = (
        "You are an expert research analyst. Summarize the provided webpage content, focusing on key company news, "
        "product updates, design guidelines, project documentation, or strategic pivots. "
        "Structure the summary with clear headings: 'Quick Highlights', 'Critical Technical Details', 'Relevance to a Meeting', and 'Potential Discussion Points'."
    )
    prompt = f"Webpage Title: {result['title']}\nWebpage Description: {result['description']}\n\nWebpage Content:\n{markdown_content[:15000]}"
    
    summary = get_gemini_response(prompt, system_instruction=system_prompt)
    
    return {
        "title": result["title"],
        "description": result["description"],
        "markdown": markdown_content,
        "summary": summary
    }

# ─────────────────────────────────────────────────────────────
#  API Endpoints: Contextual Agenda Generation
# ─────────────────────────────────────────────────────────────

@app.post("/api/meetings/{meeting_id}/generate-agenda")
async def generate_meeting_agenda(meeting_id: int, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    # 1. Fetch meeting
    cursor.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,))
    meeting_row = cursor.fetchone()
    if not meeting_row:
        raise HTTPException(status_code=404, detail="Meeting not found")
    meeting = dict(meeting_row)
    
    # 2. Get pre-meeting web research
    research_summary = meeting.get("research_summary") or ""
    research_url = meeting.get("research_url")
    research_markdown = meeting.get("research_markdown") or ""
    
    # If research URL is specified but research has not been performed yet, crawl it live!
    if research_url and not research_summary:
        logger.info(f"Auto-crawling {research_url} before generating agenda...")
        crawl_res = await crawl_url_with_firecrawl(research_url)
        if crawl_res.get("success"):
            research_markdown = crawl_res["markdown"]
            # Analyze
            prompt = f"Webpage Title: {crawl_res['title']}\nWebpage Description: {crawl_res['description']}\n\nWebpage Content:\n{research_markdown[:15000]}"
            sys_pr = "Summarize the webpage content, focusing on key company news or project documentation details relevant to a kickoff or tech review sync."
            research_summary = get_gemini_response(prompt, sys_pr)
            
            # Save research back to meeting
            cursor.execute("""
            UPDATE meetings 
            SET research_summary = ?, research_markdown = ? 
            WHERE id = ?
            """, (research_summary, research_markdown, meeting_id))
            conn.commit()
            
    # 3. Fetch past discussions/memories. We use semantic search based on meeting description and title
    search_query = f"{meeting['title']} {meeting['description'] or ''}"
    past_memories = []
    
    # Get all memories to run similarity
    cursor.execute("SELECT id, content, category, embedding FROM memories")
    mem_rows = cursor.fetchall()
    query_emb = get_gemini_embedding(search_query)
    
    scored_memories = []
    if query_emb:
        for m_row in mem_rows:
            m_dict = dict(m_row)
            emb_str = m_dict.pop("embedding")
            sim = 0.0
            if emb_str:
                try:
                    emb = json.loads(emb_str)
                    dot = sum(a * b for a, b in zip(query_emb, emb))
                    na = math.sqrt(sum(a*a for a in query_emb))
                    nb = math.sqrt(sum(b*b for b in emb))
                    if na > 0 and nb > 0:
                        sim = dot / (na * nb)
                except Exception:
                    pass
            m_dict["score"] = sim
            scored_memories.append(m_dict)
        # Sort and take top 5
        scored_memories.sort(key=lambda x: x["score"], reverse=True)
        past_memories = [m["content"] for m in scored_memories[:5] if m["score"] > 0.35]
    
    # If no semantic matches or API key not available, fallback to recent memories
    if not past_memories:
        cursor.execute("SELECT content FROM memories ORDER BY id DESC LIMIT 5")
        past_memories = [r[0] for r in cursor.fetchall()]
        
    # 4. Fetch pending action items
    cursor.execute("SELECT description, assigned_to, due_date FROM action_items WHERE status = 'pending'")
    pending_actions = [f"- [ ] {r[0]} (Assigned: {r[1]}, Due: {r[2] or 'No date'})" for r in cursor.fetchall()]
    
    # 5. Fetch all stakeholders for context (we can match stakeholders by name if they appear in title/desc, or just list general expectations)
    cursor.execute("SELECT name, role, preferences FROM stakeholders")
    stakeholders = [f"- {r[0]} ({r[1]}): {r[2]}" for r in cursor.fetchall()]
    
    # 6. Build the prompt for Gemini
    prompt = f"""
Upcoming Meeting:
Title: {meeting['title']}
Description: {meeting['description'] or 'No description provided.'}
Date/Time: {meeting['meeting_date']}

Pre-meeting Web Research Context (Scraped from {research_url or 'N/A'}):
{research_summary or 'No pre-meeting web research summary available.'}

Relevant Historical Context & Discussion Memories (Memento):
{chr(10).join(f"- {m}" for m in past_memories) if past_memories else "No relevant historical discussions found in memory."}

Active Pending Action Items:
{chr(10).join(pending_actions) if pending_actions else "No pending action items."}

Key Stakeholders & Their Preferences:
{chr(10).join(stakeholders) if stakeholders else "No stakeholder records."}

Instructions:
Generate a highly detailed, professional, and actionable meeting agenda.
Structure it in beautiful Markdown with the following sections:
1. **Meeting Brief & Goals**: 2-3 sentences explaining the core objective of this meeting.
2. **Crucial Pre-Meeting Research Highlights**: Summarize the news or project documentation that participants should review beforehand, linking it directly to why it matters for this meeting.
3. **Previous Context & Follow-ups**: Remind the team of past decisions and status updates on pending action items.
4. **Stakeholder Briefing Notes**: Remind the host of important stakeholder preferences (e.g., 'Make sure to keep high-level timelines clear for Sarah, and be ready with Redis data models for David').
5. **Agenda Items**: A breakdown of discussion topics, estimated duration, lead speaker, and critical questions to resolve for each.
6. **Next Steps**: A blank template for action items.
"""
    
    system_instruction = (
        "You are Eternal, an advanced executive meeting assistant. You synthesize complex web research, "
        "historical meeting memories, action items, and personal stakeholder preferences into high-value, "
        "personalized agendas that prepare professionals to run highly effective meetings."
    )
    
    agenda = get_gemini_response(prompt, system_instruction=system_instruction)
    
    # Save agenda to meeting
    cursor.execute("UPDATE meetings SET agenda = ? WHERE id = ?", (agenda, meeting_id))
    conn.commit()
    
    return {"agenda": agenda}

# ─────────────────────────────────────────────────────────────
#  API Endpoints: Meeting Transcript Processing & Memory Extraction
# ─────────────────────────────────────────────────────────────

@app.post("/api/meetings/{meeting_id}/process-transcript")
def process_transcript(meeting_id: int, conn: sqlite3.Connection = Depends(get_db)):
    cursor = conn.cursor()
    cursor.execute("SELECT title, description, transcript FROM meetings WHERE id = ?", (meeting_id,))
    row = cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Meeting not found")
        
    meeting = dict(row)
    transcript = meeting.get("transcript")
    if not transcript or len(transcript.strip()) < 10:
        raise HTTPException(status_code=400, detail="Transcript is too short or empty. Please add raw notes or transcript first.")
        
    # 1. Generate Summary
    summary_prompt = f"""
Meeting Title: {meeting['title']}
Description: {meeting['description'] or ''}

Transcript:
{transcript}

Instructions:
Generate a concise, professional summary of the meeting. Include:
1. Executive Summary: What was decided.
2. Discussion Details: Key topics and perspectives.
3. Next Steps: Summary of who is doing what.
"""
    summary = get_gemini_response(summary_prompt, "You are a professional meeting scribe. Write concise, accurate, and actionable summaries.")
    
    # 2. Extract Atomic Memories (Memento)
    memory_prompt = f"""
Based on this meeting transcript, extract a list of critical long-term facts, decisions, preferences, or project updates that should be remembered for future meetings.
Do not extract action items. Only extract factual knowledge, design decisions, tech stack selections, or stakeholder constraints.

Meeting Title: {meeting['title']}

Transcript:
{transcript}

Instructions:
Return a JSON array of strings representing the memories.
Example:
[
  "Kubernetes migration is delayed until Q4 to avoid launch disruptions.",
  "Sarah Jenkins prefers visual reports over text docs.",
  "Redis cache will be used to resolve latency on the dashboard API."
]
Return ONLY raw JSON, with no markdown code blocks, backticks, or other text.
"""
    memories_json_raw = get_gemini_response(memory_prompt, "You are an AI memory processor. Extract long-term facts in raw JSON list format.")
    
    # Cleanup JSON formatting from markdown codeblocks if LLM returned them
    clean_json = memories_json_raw.strip()
    if clean_json.startswith("```json"):
        clean_json = clean_json[7:]
    if clean_json.startswith("```"):
        clean_json = clean_json[3:]
    if clean_json.endswith("```"):
        clean_json = clean_json[:-3]
    clean_json = clean_json.strip()
    
    memories = []
    try:
        memories = json.loads(clean_json)
    except Exception as e:
        logger.error(f"Failed to parse memories JSON: {e}. Raw content: {memories_json_raw}")
        # Manual fallback line parsing if JSON fails
        for line in memories_json_raw.split("\n"):
            line = line.strip().strip('"').strip("'").strip("-").strip("*").strip()
            if len(line) > 15 and not line.startswith("[") and not line.endswith("]"):
                memories.append(line)

    now = datetime.now(timezone.utc).isoformat()
    # Save memories to database
    for memory_content in memories:
        # Determine category automatically
        cat_prompt = f"Categorize this memory into one of these: 'general', 'project', 'technical', 'stakeholder'. Memory: '{memory_content}'. Return only the category word."
        category = get_gemini_response(cat_prompt).strip().lower()
        if category not in ['general', 'project', 'technical', 'stakeholder']:
            category = 'general'
            
        emb = get_gemini_embedding(memory_content)
        emb_json = json.dumps(emb) if emb else None
        
        cursor.execute("""
        INSERT INTO memories (meeting_id, content, category, embedding, created_at)
        VALUES (?, ?, ?, ?, ?)
        """, (meeting_id, memory_content, category, emb_json, now))
        
    # 3. Extract Action Items
    action_prompt = f"""
From the meeting transcript below, extract all action items. For each, determine the description, who it is assigned to, and a tentative due date if mentioned.

Meeting Title: {meeting['title']}
Transcript:
{transcript}

Instructions:
Return a JSON array of objects representing the action items.
Example:
[
  {{"description": "Set up Redis caching to resolve dashboard API latency", "assigned_to": "David Chen", "due_date": "2026-07-05"}},
  {{"description": "Approve design contract", "assigned_to": "Marcus Aurelius", "due_date": "2026-06-30"}}
]
Return ONLY raw JSON, with no markdown code blocks, backticks, or other text.
"""
    actions_json_raw = get_gemini_response(action_prompt, "You are an AI task extractor. Extract action items in raw JSON list of objects format.")
    
    clean_action_json = actions_json_raw.strip()
    if clean_action_json.startswith("```json"):
        clean_action_json = clean_action_json[7:]
    if clean_action_json.startswith("```"):
        clean_action_json = clean_action_json[3:]
    if clean_action_json.endswith("```"):
        clean_action_json = clean_action_json[:-3]
    clean_action_json = clean_action_json.strip()
    
    action_items = []
    try:
        action_items = json.loads(clean_action_json)
    except Exception as e:
        logger.error(f"Failed to parse action items JSON: {e}. Raw content: {actions_json_raw}")
        
    for ai in action_items:
        desc = ai.get("description")
        assigned = ai.get("assigned_to", "Unassigned")
        due = ai.get("due_date")
        if desc:
            cursor.execute("""
            INSERT INTO action_items (meeting_id, description, assigned_to, due_date, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """, (meeting_id, desc, assigned, due, 'pending', now))
            
    # Update meeting status to completed, and save summary
    cursor.execute("""
    UPDATE meetings 
    SET status = 'completed', summary = ? 
    WHERE id = ?
    """, (summary, meeting_id))
    
    conn.commit()
    
    return {
        "status": "completed",
        "summary": summary,
        "memories_extracted": len(memories),
        "action_items_extracted": len(action_items)
    }

# ─────────────────────────────────────────────────────────────
#  API Endpoints: Google Calendar Integration & Mock Events
# ─────────────────────────────────────────────────────────────

@app.get("/api/calendar/meetings")
def get_calendar_meetings(conn: sqlite3.Connection = Depends(get_db)):
    """
    Fetch upcoming events. Under the hood, this simulates calendar events
    which is standard practice when developer accounts are missing, 
    but provides a sync mechanism to import them into Memento.
    """
    now = datetime.now(timezone.utc)
    # Return 3 realistic mock meetings on the user's schedule
    mock_events = [
        {
            "id": "cal_mock_001",
            "title": "Sarah Jenkins 1-on-1: Q3 Priorities",
            "description": "Weekly sync with Sarah to align on design contracts, Q3 roadmap, and review mobile layouts.",
            "meeting_date": (now.replace(hour=9, minute=0, second=0).isoformat()),
            "research_url": "https://news.ycombinator.com",
            "attendees": ["Sarah Jenkins"],
            "imported": False
        },
        {
            "id": "cal_mock_002",
            "title": "David Chen & Infrastructure Alignment",
            "description": "Deep dive into Redis cache layer implementation, API database query optimization, and latency tracking.",
            "meeting_date": (now.replace(hour=11, minute=30, second=0).isoformat()),
            "research_url": "https://redis.io/docs/latest/develop/data-types/",
            "attendees": ["David Chen"],
            "imported": False
        },
        {
            "id": "cal_mock_003",
            "title": "Board Review: Q3 Budget & Timeline Review",
            "description": "Reviewing budget status with Marcus Aurelius. Discussing external agency fees ($15k limit) and project blockers.",
            "meeting_date": (now.replace(hour=15, minute=0, second=0).isoformat()),
            "research_url": "https://www.ft.com",
            "attendees": ["Marcus Aurelius", "Sarah Jenkins"],
            "imported": False
        }
    ]
    
    # Check if these are already imported into our meetings table
    cursor = conn.cursor()
    for ev in mock_events:
        cursor.execute("SELECT id FROM meetings WHERE title = ? AND meeting_date = ?", (ev["title"], ev["meeting_date"]))
        row = cursor.fetchone()
        if row:
            ev["imported"] = True
            ev["db_id"] = row[0]
            
    return mock_events

# Mount Static Files
os.makedirs("static", exist_ok=True)
app.mount("/", StaticFiles(directory="static", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    # Use environment configurations if specified
    port = int(os.getenv("PORT", 8000))
    host = os.getenv("HOST", "127.0.0.1")
    uvicorn.run(app, host=host, port=port)
