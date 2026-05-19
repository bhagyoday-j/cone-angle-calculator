document.addEventListener('DOMContentLoaded', () => {
    const videoElement = document.getElementById('videoElement');
    const captureCanvas = document.getElementById('captureCanvas');
    const overlayCanvas = document.getElementById('overlayCanvas');
    const startBtn = document.getElementById('startBtn');
    const captureBtn = document.getElementById('captureBtn');
    const uploadBtn = document.getElementById('uploadBtn');
    const fileInput = document.getElementById('fileInput');
    const resetBtn = document.getElementById('resetBtn');
    const resultsSection = document.getElementById('resultsSection');
    const loadingOverlay = document.getElementById('loadingOverlay');
    const scanLine = document.querySelector('.scan-line');
    
    // Result elements
    const resAngle = document.getElementById('resAngle');
    const resHeight = document.getElementById('resHeight');
    const resDiameter = document.getElementById('resDiameter');
    const processedImg = document.getElementById('processedImg');
    const edgeImg = document.getElementById('edgeImg');
    
    let stream = null;

    // Start/Stop Camera
    startBtn.addEventListener('click', async () => {
        if (stream) {
            // Stop camera
            stream.getTracks().forEach(track => track.stop());
            stream = null;
            videoElement.srcObject = null;
            
            const ctx = overlayCanvas.getContext('2d');
            ctx.clearRect(0, 0, overlayCanvas.width, overlayCanvas.height);
            
            startBtn.textContent = 'Start Camera';
            startBtn.classList.remove('outline');
            startBtn.classList.add('primary');
            captureBtn.disabled = true;
            return;
        }

        try {
            stream = await navigator.mediaDevices.getUserMedia({ 
                video: { facingMode: 'environment' } // Prefer back camera on mobile
            });
            videoElement.srcObject = stream;
            
            // Show guide overlay once video plays
            videoElement.onplaying = () => {
                drawGuideOverlay();
            };

            startBtn.textContent = 'Stop Camera';
            startBtn.classList.remove('primary');
            startBtn.classList.add('outline');
            captureBtn.disabled = false;
        } catch (err) {
            console.error('Error accessing camera:', err);
            alert('Could not access camera. Please ensure permissions are granted.');
        }
    });

    // Upload Image functionality
    uploadBtn.addEventListener('click', () => {
        fileInput.click();
    });

    fileInput.addEventListener('change', (e) => {
        if (e.target.files && e.target.files.length > 0) {
            const file = e.target.files[0];
            sendImageForAnalysis(file);
            // Reset input so the same file can be selected again if needed
            e.target.value = '';
        }
    });

    // Draw a helpful guide overlay
    function drawGuideOverlay() {
        overlayCanvas.width = videoElement.clientWidth;
        overlayCanvas.height = videoElement.clientHeight;
        const ctx = overlayCanvas.getContext('2d');
        
        ctx.clearRect(0, 0, overlayCanvas.width, overlayCanvas.height);
        
        // Draw center guide box
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.5)';
        ctx.lineWidth = 2;
        ctx.setLineDash([5, 15]);
        
        const w = overlayCanvas.width * 0.8;
        const h = overlayCanvas.height * 0.8;
        const x = (overlayCanvas.width - w) / 2;
        const y = (overlayCanvas.height - h) / 2;
        
        ctx.strokeRect(x, y, w, h);
        
        // Add text instruction
        ctx.fillStyle = 'rgba(255, 255, 255, 0.7)';
        ctx.font = '14px Inter';
        ctx.textAlign = 'center';
        ctx.fillText('Align powder cone within the box', overlayCanvas.width / 2, y - 15);
    }

    // Handle window resize for overlay
    window.addEventListener('resize', () => {
        if (stream) {
            drawGuideOverlay();
        }
    });

    // Capture Image
    captureBtn.addEventListener('click', () => {
        if (!stream) return;

        // Visual feedback
        scanLine.style.display = 'block';
        setTimeout(() => { scanLine.style.display = 'none'; }, 500);

        // Set canvas dimensions to match video stream exactly
        captureCanvas.width = videoElement.videoWidth;
        captureCanvas.height = videoElement.videoHeight;
        
        const ctx = captureCanvas.getContext('2d');
        ctx.drawImage(videoElement, 0, 0, captureCanvas.width, captureCanvas.height);
        
        // Convert canvas to blob
        captureCanvas.toBlob((blob) => {
            sendImageForAnalysis(blob);
        }, 'image/jpeg', 0.95);
    });

    // Send to backend
    async function sendImageForAnalysis(imageBlob) {
        loadingOverlay.style.display = 'flex';
        
        const formData = new FormData();
        formData.append('image', imageBlob, 'capture.jpg');
        
        const pixelsPerCm = document.getElementById('calibrationInput').value;
        formData.append('pixels_per_cm', pixelsPerCm);

        try {
            const response = await fetch('/analyze', {
                method: 'POST',
                body: formData
            });

            if (!response.ok) {
                const errData = await response.json();
                throw new Error(errData.error || 'Server error');
            }

            const data = await response.json();
            displayResults(data);
            
        } catch (error) {
            console.error('Analysis failed:', error);
            alert(`Analysis failed: ${error.message}`);
            loadingOverlay.style.display = 'none';
        }
    }

    // Display Results
    function displayResults(data) {
        loadingOverlay.style.display = 'none';
        
        // Hide camera section, show results
        document.querySelector('.camera-section').style.display = 'none';
        resultsSection.style.display = 'block';
        
        // Populate metrics
        resAngle.textContent = `${data.angle}°`;
        resHeight.textContent = data.height;
        resDiameter.textContent = data.diameter;
        
        // Display images
        processedImg.src = data.processed_image;
        edgeImg.src = data.edge_image;
    }

    // Reset for another measurement
    resetBtn.addEventListener('click', () => {
        resultsSection.style.display = 'none';
        document.querySelector('.camera-section').style.display = 'block';
        
        if (stream) {
            // Re-draw overlay in case dimensions changed
            setTimeout(drawGuideOverlay, 100);
        }
    });
});
