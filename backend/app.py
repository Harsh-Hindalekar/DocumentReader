# backend/app.py
from flask import Flask, request, jsonify
from flask_cors import CORS
import os
from dotenv import load_dotenv
import google.generativeai as genai
import textwrap # For text splitting
import numpy as np # For numerical operations (cosine similarity)
import sqlite3 # For simple database
import PyPDF2 # For PDF text extraction
from docx import Document # For DOCX text extraction

# Load environment variables from .env file
load_dotenv()

app = Flask(__name__)
CORS(app)

# Configure Google Gemini API
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY environment variable not set. Please set it in a .env file or your system.")
genai.configure(api_key=GEMINI_API_KEY)

MODEL_NAME = "gemini-1.5-flash" # Use the working model name
generative_model = genai.GenerativeModel(MODEL_NAME)
embedding_model = 'models/embedding-001' # Dedicated embedding model

# --- Database setup for storing document chunks and embeddings ---
DATABASE = 'documents.db'

def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row # This allows access to columns by name
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS document_chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            chunk_text TEXT NOT NULL,
            embedding BLOB NOT NULL, -- BLOB for storing binary data (numpy array)
            FOREIGN KEY (document_id) REFERENCES documents(id)
        )
    ''')
    conn.commit()
    conn.close()

# Initialize the database when the app starts
with app.app_context():
    init_db()


@app.route('/')
def home():
    return "SmartDoc Explorer Backend is running!"

# Helper function to split text into chunks
def split_text_into_chunks(text, chunk_size=1000, overlap=100):
    # Ensure text is a string
    if not isinstance(text, str):
        text = str(text) # Convert to string if it's not already

    # textwrap.wrap can return an empty list if text is empty or only whitespace
    if not text.strip():
        return []

    chunks = textwrap.wrap(text, width=chunk_size, break_long_words=False, replace_whitespace=False)
    final_chunks = []
    for i, chunk in enumerate(chunks):
        if i > 0:
            # Add overlap from previous chunk
            overlap_text = chunks[i-1][-(overlap):]
            final_chunks.append(overlap_text + chunk)
        else:
            final_chunks.append(chunk)
    return final_chunks

# Helper function to get embeddings
def get_embedding(text):
    try:
        # Ensure text is not empty, as embedding API might fail on empty string
        if not text.strip():
            return None
        response = genai.embed_content(model=embedding_model, content=text)
        return response['embedding']
    except Exception as e:
        print(f"Error getting embedding for text: '{text[:50]}...': {e}")
        return None

# --- Helper functions for text extraction ---
def extract_text_from_pdf(file_path):
    text = ""
    try:
        with open(file_path, 'rb') as file:
            reader = PyPDF2.PdfReader(file)
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text: # Only add if text was extracted from the page
                    text += page_text + "\n"
    except Exception as e:
        print(f"Error extracting text from PDF {file_path}: {e}")
        raise
    return text

def extract_text_from_docx(file_path):
    text = ""
    try:
        doc = Document(file_path)
        for paragraph in doc.paragraphs:
            text += paragraph.text + "\n"
    except Exception as e:
        print(f"Error extracting text from DOCX {file_path}: {e}")
        raise
    return text

# --- NEW/MODIFIED ROUTE: To handle document upload and processing ---
@app.route('/api/upload-document', methods=['POST']) # This is the correct endpoint name
def upload_document():
    temp_file_path = None # Initialize to None
    try:
        if 'document' not in request.files:
            return jsonify({"error": "No document file provided."}), 400

        file = request.files['document']
        if file.filename == '':
            return jsonify({"error": "No selected file."}), 400

        # Create a temporary file to save the uploaded content
        temp_dir = "temp"
        os.makedirs(temp_dir, exist_ok=True) # Ensure temp directory exists
        temp_file_path = os.path.join(temp_dir, file.filename)
        file.save(temp_file_path)

        document_title = file.filename
        document_content = ""

        # Determine file type and extract text
        if document_title.lower().endswith('.txt'):
            with open(temp_file_path, 'r', encoding='utf-8') as f:
                document_content = f.read()
        elif document_title.lower().endswith('.pdf'):
            document_content = extract_text_from_pdf(temp_file_path)
        elif document_title.lower().endswith('.docx'):
            document_content = extract_text_from_docx(temp_file_path)
        else:
            return jsonify({"error": "Unsupported file type. Only .txt, .pdf, .docx are supported."}), 400

        # Now, proceed with chunking and embedding generation
        conn = get_db_connection()
        cursor = conn.cursor()

        # 1. Store the main document metadata
        cursor.execute("INSERT INTO documents (title, content) VALUES (?, ?)", (document_title, document_content))
        document_id = cursor.lastrowid

        # 2. Split into chunks
        chunks = split_text_into_chunks(document_content)
        processed_chunks_count = 0

        # 3. Generate embeddings for each chunk and store
        if chunks: # Only proceed if there are chunks to process
            for chunk_text in chunks:
                embedding = get_embedding(chunk_text)
                if embedding is not None: # Check for None explicitly
                    cursor.execute(
                        "INSERT INTO document_chunks (document_id, chunk_text, embedding) VALUES (?, ?, ?)",
                        (document_id, chunk_text, sqlite3.Binary(np.array(embedding, dtype=np.float32).tobytes()))
                    )
                    processed_chunks_count += 1
                else:
                    print(f"Warning: Failed to get embedding for a chunk in document {document_id}.")
        else:
            print(f"Warning: No chunks generated for document {document_id} - {document_title}.")


        conn.commit()
        conn.close()

        # Clean up the temporary file after processing
        if os.path.exists(temp_file_path):
            os.remove(temp_file_path)

        if processed_chunks_count == 0:
            # If no chunks were processed, it might be an empty or unreadable document
            return jsonify({"error": "No valid chunks could be processed for embeddings. Document might be empty or unreadable."}, 500)

        return jsonify({
            "message": "Document processed and indexed successfully!",
            "document_id": document_id,
            "chunks_processed": processed_chunks_count,
            "document_title": document_title # Send back title for frontend display
        })

    except Exception as e:
        print(f"Error in /api/upload-document: {e}")
        # Ensure temp file is cleaned up even on error
        if temp_file_path and os.path.exists(temp_file_path):
            os.remove(temp_file_path)
        return jsonify({"error": f"An internal server error occurred during document processing: {str(e)}"}), 500

# Helper function for Cosine Similarity
def cosine_similarity(vec1, vec2):
    # Ensure vectors are numpy arrays for calculation
    vec1 = np.array(vec1, dtype=np.float32)
    vec2 = np.array(vec2, dtype=np.float32)
    dot_product = np.dot(vec1, vec2)
    norm_a = np.linalg.norm(vec1)
    norm_b = np.linalg.norm(vec2)
    if norm_a == 0 or norm_b == 0:
        return 0
    return dot_product / (norm_a * norm_b)

# --- MODIFIED ROUTE: To ask a question (now using RAG) ---
@app.route('/api/ask-document', methods=['POST'])
def ask_document():
    try:
        data = request.json
        document_id = data.get('document_id')
        user_question = data.get('question')

        if not document_id:
            return jsonify({"error": "No document ID provided."}), 400
        if not user_question:
            return jsonify({"error": "No question provided."}), 400

        conn = get_db_connection()
        cursor = conn.cursor()

        # 1. Get embedding for the user's question
        question_embedding = get_embedding(user_question)
        if question_embedding is None:
            return jsonify({"error": "Could not generate embedding for the question."}), 500

        # 2. Retrieve document chunks and their embeddings for the given document
        cursor.execute("SELECT chunk_text, embedding FROM document_chunks WHERE document_id = ?", (document_id,))
        chunks_data = cursor.fetchall()
        conn.close()

        if not chunks_data:
            return jsonify({"error": "No chunks found for this document ID. Please process the document first."}, 404)

        # 3. Find the most relevant chunks using similarity search
        relevant_chunks = []
        for chunk_text, embedding_blob in chunks_data:
            # Convert BLOB back to numpy array
            chunk_embedding = np.frombuffer(embedding_blob, dtype=np.float32)
            similarity = cosine_similarity(question_embedding, chunk_embedding)
            relevant_chunks.append({"text": chunk_text, "similarity": similarity})

        # Sort by similarity in descending order and take the top N chunks
        relevant_chunks = sorted(relevant_chunks, key=lambda x: x['similarity'], reverse=True)[:3]

        context_for_ai = "\n---\n".join([c['text'] for c in relevant_chunks])

        # 4. Construct the prompt for the Gemini AI with retrieved context
        prompt = f"""
        You are a helpful assistant specialized in answering questions based on the "Document Content" provided below.
        Please answer the user's question ONLY using the information directly available in the "Document Content".
        If the answer is not explicitly present in the document, state that you cannot find the information in the provided document.
        Do not make up information.

        Document Content:
        ---
        {context_for_ai}
        ---

        User Question:
        {user_question}
        """

        # 5. Call the Google Gemini API with the augmented prompt
        response = generative_model.generate_content(prompt)

        ai_answer = response.text
        return jsonify({"answer": ai_answer})

    except Exception as e:
        print(f"Error in /api/ask-document (RAG): {e}")
        return jsonify({"error": f"An internal server error occurred: {str(e)}"}), 500

# --- NEW ROUTE: To get a list of all uploaded documents ---
@app.route('/api/documents', methods=['GET'])
def list_documents():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, title FROM documents ORDER BY id DESC")
        documents = cursor.fetchall()
        conn.close()

        documents_list = [{"id": doc['id'], "title": doc['title']} for doc in documents]
        return jsonify(documents_list)

    except Exception as e:
        print(f"Error in /api/documents: {e}")
        return jsonify({"error": f"An internal server error occurred: {str(e)}"}), 500


if __name__ == '__main__':
    app.run(debug=True, port=5000)