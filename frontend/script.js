document.addEventListener('DOMContentLoaded', () => {
    const documentUploadInput = document.getElementById('documentUpload');
    const uploadButton = document.getElementById('uploadButton');
    const uploadStatus = document.getElementById('uploadStatus');
    const documentContentTextarea = document.getElementById('documentContent');
    const userQuestionInput = document.getElementById('userQuestion');
    const askButton = document.getElementById('askButton');
    const aiAnswerParagraph = document.getElementById('aiAnswer');
    const loadingMessage = document.getElementById('loadingMessage');
    const errorMessage = document.getElementById('errorMessage');

    // NEW ELEMENTS
    const documentSelect = document.getElementById('documentSelect');
    const selectedDocStatus = document.getElementById('selectedDocStatus');

    let currentDocumentId = null;
    let uploadedDocumentText = ''; // Still useful for displaying in textarea

    // --- NEW FUNCTION: Fetch and display list of documents ---
    async function fetchDocuments() {
        try {
            const response = await fetch('http://localhost:5000/api/documents');
            if (!response.ok) {
                throw new Error('Failed to fetch document list.');
            }
            const documents = await response.json();

            // Clear existing options, keep the default one
            documentSelect.innerHTML = '<option value="">-- Select a Document --</option>';

            if (documents.length === 0) {
                documentSelect.innerHTML += '<option value="" disabled>No documents uploaded yet.</option>';
            } else {
                documents.forEach(doc => {
                    const option = document.createElement('option');
                    option.value = doc.id;
                    option.textContent = doc.title;
                    documentSelect.appendChild(option);
                });
            }
        } catch (error) {
            console.error('Error fetching documents:', error);
            selectedDocStatus.textContent = `Error loading documents: ${error.message}`;
            selectedDocStatus.style.color = 'red';
        }
    }

    // --- NEW: Event Listener for Document Selection ---
    documentSelect.addEventListener('change', async () => {
        const selectedId = documentSelect.value;
        currentDocumentId = null; // Reset current document
        documentContentTextarea.value = ''; // Clear displayed content
        uploadedDocumentText = '';
        askButton.disabled = true; // Disable ask button until new doc is loaded
        aiAnswerParagraph.textContent = ''; // Clear previous answer
        errorMessage.style.display = 'none'; // Hide errors

        if (selectedId) {
            currentDocumentId = selectedId;
            selectedDocStatus.textContent = `Document ID ${selectedId} selected.`;
            selectedDocStatus.style.color = 'blue';
            askButton.disabled = false; // Enable ask button for selected doc
            // In a more advanced version, you might fetch the content of the selected doc here
            // For now, we only store the ID.
        } else {
            selectedDocStatus.textContent = 'No document selected.';
            selectedDocStatus.style.color = 'gray';
        }
    });

    // --- Existing Event Listener for Upload Button (Modified to refresh list) ---
    uploadButton.addEventListener('click', async () => {
        const file = documentUploadInput.files[0];
        if (!file) {
            errorMessage.textContent = 'Please select a file to upload.';
            errorMessage.style.display = 'block';
            return;
        }

        uploadStatus.textContent = 'Uploading and processing document...';
        uploadStatus.style.color = 'orange';
        errorMessage.style.display = 'none';
        askButton.disabled = true;
        loadingMessage.style.display = 'block';

        const reader = new FileReader();
        reader.onload = (e) => {
            uploadedDocumentText = e.target.result;
            documentContentTextarea.value = uploadedDocumentText;
        };
        reader.onerror = () => {
            uploadedDocumentText = '';
            documentContentTextarea.value = 'Error reading file content locally.';
        };
        reader.readAsText(file);

        try {
            const formData = new FormData();
            formData.append('document', file);

            const response = await fetch('http://localhost:5000/api/upload-document', {
                method: 'POST',
                body: formData,
            });

            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.error || 'Failed to process document on server.');
            }

            const data = await response.json();
            currentDocumentId = data.document_id;
            uploadStatus.textContent = `Document "${data.document_title}" processed. Chunks: ${data.chunks_processed}.`;
            uploadStatus.style.color = 'green';
            askButton.disabled = false;
            fetchDocuments(); // NEW: Refresh the document list after a successful upload
            documentSelect.value = currentDocumentId; // Select the newly uploaded document
            selectedDocStatus.textContent = `Document ID ${currentDocumentId} selected.`;
            selectedDocStatus.style.color = 'blue';

        } catch (error) {
            console.error('Error processing document:', error);
            uploadStatus.textContent = `Error processing document: ${error.message}`;
            uploadStatus.style.color = 'red';
            errorMessage.style.display = 'block';
            errorMessage.textContent = `Document processing failed: ${error.message}`;
            currentDocumentId = null;
            askButton.disabled = true;
        } finally {
            loadingMessage.style.display = 'none';
        }
    });

    // Existing Event Listener for file input change
    documentUploadInput.addEventListener('change', (event) => {
        const file = event.target.files[0];
        if (file) {
            uploadStatus.textContent = `File selected: ${file.name}. Click 'Upload Document' to process.`;
            uploadStatus.style.color = 'blue';
            errorMessage.style.display = 'none';
            documentContentTextarea.value = '';
            uploadedDocumentText = '';
            askButton.disabled = true;
            currentDocumentId = null;
        } else {
            uploadStatus.textContent = '';
            documentContentTextarea.value = '';
            uploadedDocumentText = '';
            currentDocumentId = null;
            askButton.disabled = true;
        }
    });

    // --- Existing Event Listener for Ask AI Button (Unchanged) ---
    askButton.addEventListener('click', async () => {
        const question = userQuestionInput.value.trim();

        if (currentDocumentId === null) {
            errorMessage.textContent = 'Please upload and process a document first, or select one from the list.';
            errorMessage.style.display = 'block';
            return;
        }

        if (question === '') {
            errorMessage.textContent = 'Please type a question.';
            errorMessage.style.display = 'block';
            return;
        }

        aiAnswerParagraph.textContent = '';
        errorMessage.style.display = 'none';
        loadingMessage.style.display = 'block';
        askButton.disabled = true;

        try {
            const response = await fetch('http://localhost:5000/api/ask-document', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    document_id: currentDocumentId,
                    question: question
                }),
            });

            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.error || 'Something went wrong on the server.');
            }

            const data = await response.json();
            aiAnswerParagraph.textContent = data.answer;
            aiAnswerParagraph.style.color = '#333';
        } catch (error) {
            console.error('Error:', error);
            errorMessage.textContent = `Error: ${error.message}`;
            errorMessage.style.display = 'block';
            aiAnswerParagraph.textContent = 'Could not get an answer.';
            aiAnswerParagraph.style.color = 'gray';
        } finally {
            loadingMessage.style.display = 'none';
            askButton.disabled = false;
        }
    });

    // --- NEW: Initial call to fetch documents when the page loads ---
    fetchDocuments();
    askButton.disabled = true; // Initially disable ask button until a document is selected/uploaded
});