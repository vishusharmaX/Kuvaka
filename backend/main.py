from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from typing import List, Optional
import pandas as pd
import io
import openai
import os

app = FastAPI()

offer_data = {}
leads_data = []
results = []

# Set your OpenAI API key here or use environment variable
openai.api_key = os.getenv("OPENAI_API_KEY", "sk-...your-key...")

class Offer(BaseModel):
    name: str
    value_props: List[str]
    ideal_use_cases: List[str]

@app.post("/offer")
def set_offer(offer: Offer):
    global offer_data
    offer_data = offer.dict()
    return {"message": "Offer saved."}

@app.post("/leads/upload")
def upload_leads(file: UploadFile = File(...)):
    if not file.filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail="Only CSV files are supported.")
    df = pd.read_csv(file.file)
    required_cols = {"name", "role", "company", "industry", "location", "linkedin_bio"}
    if not required_cols.issubset(df.columns):
        raise HTTPException(status_code=400, detail=f"CSV must have columns: {required_cols}")
    global leads_data
    leads_data = df.to_dict(orient="records")
    return {"message": f"Uploaded {len(leads_data)} leads."}

# Helper: Rule-based scoring
def rule_score(lead, offer):
    score = 0
    # Role relevance
    role = lead.get("role", "").lower()
    if any(x in role for x in ["head", "chief", "vp", "founder", "owner", "director"]):
        score += 20  # decision maker
    elif any(x in role for x in ["manager", "lead", "specialist", "consultant"]):
        score += 10  # influencer
    # Industry match
    icp = offer.get("ideal_use_cases", [])
    industry = lead.get("industry", "").lower()
    if any(x.lower() in industry for x in icp):
        score += 20
    elif any(x.lower().split()[0] in industry for x in icp):
        score += 10
    # Data completeness
    if all(lead.get(col) for col in ["name", "role", "company", "industry", "location", "linkedin_bio"]):
        score += 10
    return score

# Helper: AI scoring
def ai_score(lead, offer):
    prompt = f"""
Offer: {offer['name']}
Value Props: {', '.join(offer['value_props'])}
Ideal Use Cases: {', '.join(offer['ideal_use_cases'])}

Prospect:
Name: {lead['name']}
Role: {lead['role']}
Company: {lead['company']}
Industry: {lead['industry']}
Location: {lead['location']}
LinkedIn Bio: {lead['linkedin_bio']}

Classify this prospect's buying intent for the offer as High, Medium, or Low, and explain in 1-2 sentences. Respond in JSON: {intent: High|Medium|Low, reasoning: explanation}"
    """
    try:
        response = openai.ChatCompletion.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=100
        )
        import json
        content = response.choices[0].message['content']
        result = json.loads(content)
        intent = result.get("intent", "Low")
        reasoning = result.get("reasoning", "")
    except Exception as e:
        intent = "Low"
        reasoning = f"AI error: {e}"
    points = {"High": 50, "Medium": 30, "Low": 10}.get(intent, 10)
    return intent, points, reasoning

@app.post("/score")
def score_leads():
    if not offer_data or not leads_data:
        raise HTTPException(status_code=400, detail="Offer and leads must be uploaded first.")
    global results
    results = []
    for lead in leads_data:
        r_score = rule_score(lead, offer_data)
        intent, ai_points, reasoning = ai_score(lead, offer_data)
        total = r_score + ai_points
        results.append({
            "name": lead["name"],
            "role": lead["role"],
            "company": lead["company"],
            "intent": intent,
            "score": total,
            "reasoning": reasoning
        })
    return {"message": f"Scored {len(results)} leads."}

@app.get("/results")
def get_results():
    return results

@app.get("/results/export")
def export_results():
    if not results:
        raise HTTPException(status_code=400, detail="No results to export.")
    df = pd.DataFrame(results)
    stream = io.StringIO()
    df.to_csv(stream, index=False)
    stream.seek(0)
    return StreamingResponse(iter([stream.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=results.csv"})
