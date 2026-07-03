import os
import base64
import numpy as np
import cv2
from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from image_processing import process_cone_image, process_particle_size_analysis

app = Flask(__name__)
CORS(app)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/particle_analysis')
def particle_analysis():
    return render_template('particle_analysis.html')

@app.route('/analyze', methods=['POST'])
def analyze():
    if 'image' not in request.files:
        return jsonify({'error': 'No image provided'}), 400
    
    file = request.files['image']
    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400

    try:
        # Read image
        in_memory_file = file.read()
        nparr = np.frombuffer(in_memory_file, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if img is None:
            return jsonify({'error': 'Invalid image format'}), 400

        # Get calibration data if provided (e.g., pixels per cm)
        pixels_per_cm = float(request.form.get('pixels_per_cm', 1.0))
        
        # Process the image
        result = process_cone_image(img, pixels_per_cm)
        
        return jsonify(result)

    except Exception as e:
        print(f"Error processing image: {e}")
        return jsonify({'error': str(e)}), 500


# ============================================================
# PARTICLE SIZE ANALYSIS MODULE - NEW ENDPOINT
# This endpoint is independent from the Angle of Repose workflow
# ============================================================

@app.route('/analyze_particle_size', methods=['POST'])
def analyze_particle_size():
    """
    Endpoint for particle size determination analysis.
    
    Expected form parameters:
    - image: The image file to analyze
    - pixels_per_cm: (optional) Calibration factor for size conversion
    - min_area_threshold: (optional) Minimum area to consider as valid particle (default: 10)
    
    Returns:
    - JSON response with particle analysis results including:
      - particle_count: Total number of detected particles
      - statistics: Summary statistics (count, average, min, max, median sizes)
      - dataframe: List of dictionaries with particle details
      - csv_data: CSV formatted particle data
      - annotated_image: Base64 encoded image with particle annotations
      - cleaned_image: Base64 encoded preprocessed image
      - histogram: Histogram data for particle size distribution
    """
    if 'image' not in request.files:
        return jsonify({'error': 'No image provided'}), 400
    
    file = request.files['image']
    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400

    try:
        # Read image
        in_memory_file = file.read()
        nparr = np.frombuffer(in_memory_file, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if img is None:
            return jsonify({'error': 'Invalid image format'}), 400

        # Get parameters from request
        pixels_per_cm = request.form.get('pixels_per_cm', None)
        if pixels_per_cm:
            pixels_per_cm = float(pixels_per_cm)
        
        min_area_threshold = int(request.form.get('min_area_threshold', 10))
        
        # Process the image for particle size analysis
        result = process_particle_size_analysis(img, pixels_per_cm, min_area_threshold)
        
        return jsonify(result)

    except Exception as e:
        print(f"Error processing particle size analysis: {e}")
        return jsonify({'error': str(e)}), 500


# ============================================================
# CSV DOWNLOAD ENDPOINT FOR PARTICLE DATA
# ============================================================

@app.route('/download_particle_csv', methods=['POST'])
def download_particle_csv():
    """
    Endpoint to download particle analysis results as CSV.
    
    Expected JSON body:
    - csv_data: CSV formatted string from particle analysis
    - filename: (optional) Name for the downloaded file
    
    Returns:
    - CSV file for download
    """
    data = request.get_json()
    
    if 'csv_data' not in data:
        return jsonify({'error': 'No CSV data provided'}), 400
    
    csv_data = data.get('csv_data')
    filename = data.get('filename', 'particle_analysis.csv')
    
    # Ensure filename ends with .csv
    if not filename.endswith('.csv'):
        filename += '.csv'
    
    return {
        'csv_data': csv_data,
        'filename': filename
    }, 200, {
        'Content-Disposition': f'attachment;filename={filename}',
        'Content-Type': 'text/csv'
    }


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
