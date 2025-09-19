import os
import json
import sqlite3
import fitz  # PyMuPDF
import google.generativeai as genai
from flask import Flask, request, jsonify, render_template, Response
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Configure the Gemini API key
try:
    api_key = os.getenv("API_KEY")
    if not api_key:
        raise ValueError("API_KEY not found in .env file")
    genai.configure(api_key=api_key)
except Exception as e:
    print(f"Error configuring Gemini API: {e}")

def get_db_connection():
    conn = sqlite3.connect('documents.db')
    conn.row_factory = sqlite3.Row
    return conn

REQUIRED_FIELDS = {
    'contract': ['party_1', 'party_2', 'signature', 'date', 'payment_terms'],
    'invoice': ['invoice_number', 'amount', 'due_date', 'tax', 'bill_to', 'bill_from']
}

def analyze_document_with_gemini(text: str) -> dict:
    # Use the latest, correct model name
    model = genai.GenerativeModel('gemini-1.5-flash-latest')

    prompt = f"""
    Analyze the following document text and strictly return a single JSON object. Do not include any other text or markdown formatting.
    The JSON object must have this exact structure:
    {{
      "document_type": "...",
      "confidence_score": "...",
      "missing_fields": [...],
      "recommendations": "..."
    }}
    JSON Field Rules:
    1.  `document_type`: Must be one of 'invoice', 'contract', or 'other'.
    2.  `confidence_score`: A float between 0.0 and 1.0.
    3.  `missing_fields`: If 'contract' or 'invoice', list missing fields from {json.dumps(REQUIRED_FIELDS)}. If 'other' or none are missing, return an empty list [].
    4.  `recommendations`: Generate a clear, actionable checklist based on the missing fields. If none, provide a positive message.
    Document Text to Analyze: --- {text} ---
    """

    try:
        # ** THE FIX IS HERE **
        # We are adding safety settings to prevent the model from being too strict
        # and blocking valid documents.
        safety_settings = {
            'HARM_CATEGORY_HARASSMENT': 'BLOCK_NONE',
            'HARM_CATEGORY_HATE_SPEECH': 'BLOCK_NONE',
            'HARM_CATEGORY_SEXUALLY_EXPLICIT': 'BLOCK_NONE',
            'HARM_CATEGORY_DANGEROUS_CONTENT': 'BLOCK_NONE',
        }
        
        response = model.generate_content(prompt, safety_settings=safety_settings)
        
        cleaned_response = response.text.strip().lstrip('```json').rstrip('```')
        analysis_json = json.loads(cleaned_response)
        return analysis_json
    except Exception as e:
        print(f"Error during Gemini API call or JSON parsing: {e}")
        # Check for specific safety-related errors if possible from the exception object
        recommendation_message = f"An error occurred during analysis: {str(e)}"
        if "safety" in str(e).lower():
             recommendation_message = "The document analysis was blocked due to the content. Please try a different document."

        return {
            "document_type": "Error",
            "confidence_score": 0.0,
            "missing_fields": [],
            "recommendations": recommendation_message
        }

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400

    if file and file.filename.endswith('.pdf'):
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        try:
            doc = fitz.open(filepath)
            extracted_text = "".join(page.get_text() for page in doc)
            doc.close()
        except Exception as e:
            return jsonify({"error": f"Failed to extract text from PDF: {e}"}), 500

        if not extracted_text.strip():
             return jsonify({"error": "PDF contains no readable text."}), 400

        analysis_result = analyze_document_with_gemini(extracted_text)

        try:
            conn = get_db_connection()
            conn.execute(
                'INSERT INTO documents (filename, document_type, confidence_score, missing_fields, recommendations, extracted_text) VALUES (?, ?, ?, ?, ?, ?)',
                (
                    filename,
                    analysis_result.get('document_type', 'Error'),
                    analysis_result.get('confidence_score', 0.0),
                    json.dumps(analysis_result.get('missing_fields', [])),
                    analysis_result.get('recommendations', 'N/A'),
                    extracted_text
                )
            )
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"Database insertion error: {e}")

        final_response = { "filename": filename, "extracted_text": extracted_text, **analysis_result }
        return jsonify(final_response)

    return jsonify({"error": "Invalid file type. Please upload a PDF."}), 400

@app.route('/download/<filename>')
def download_report(filename):
    conn = get_db_connection()
    doc = conn.execute('SELECT * FROM documents WHERE filename = ? ORDER BY id DESC LIMIT 1', (filename,)).fetchone()
    conn.close()

    if doc is None:
        return "Document not found.", 404

    # Sanitize filename for the report
    report_filename = secure_filename(doc['filename'])

    report_content = f"""Analysis Report for: {doc['filename']}
==================================================
Document Type: {doc['document_type']}
Confidence Score: {doc['confidence_score'] * 100:.1f}%
Missing Fields: - {', '.join(json.loads(doc['missing_fields'])) if doc['missing_fields'] != '[]' else 'None'}
Improvement Checklist: - {doc['recommendations']}
==================================================
Extracted Text Preview:
==================================================
{doc['extracted_text']}"""
    
    return Response(
        report_content,
        mimetype="text/plain",
        headers={"Content-disposition": f"attachment; filename=report_{report_filename}.txt"}
    )

if __name__ == '__main__':
    app.run(debug=True)

