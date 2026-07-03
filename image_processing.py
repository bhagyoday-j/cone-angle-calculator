import cv2
import numpy as np
import base64
import math
import pandas as pd
from io import StringIO

def process_cone_image(img, pixels_per_cm=1.0):
    # 1. Resize image for consistent processing speed and parameters
    max_dimension = 800
    height, width = img.shape[:2]
    scale_factor = 1.0
    if max(height, width) > max_dimension:
        scale_factor = max_dimension / max(height, width)
        img = cv2.resize(img, (int(width * scale_factor), int(height * scale_factor)))
    
    original_img = img.copy()
    
    # 2. Convert to grayscale
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    
    # 3. Normalize lighting conditions using CLAHE (Contrast Limited Adaptive Histogram Equalization)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
    gray = clahe.apply(gray)
    
    # 4. Apply bilateral filter to keep edges sharp while blurring background
    blurred = cv2.bilateralFilter(gray, 9, 75, 75)
    
    # 5. Otsu's Thresholding to create a binary mask
    # We apply a slight Gaussian Blur specifically for Otsu to work better
    blur_for_otsu = cv2.GaussianBlur(blurred, (5, 5), 0)
    _, mask = cv2.threshold(blur_for_otsu, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    
    # In some cases, Otsu might invert the mask (background becomes white, object black).
    # Since the cone is usually centered, we check the borders. If border is mostly white, invert it.
    border_pixels = np.concatenate([mask[0,:], mask[-1,:], mask[:,0], mask[:,-1]])
    if np.mean(border_pixels) > 127:
        mask = cv2.bitwise_not(mask)
        
    # 6. Morphological Operations to clean the mask
    # Close small holes inside the object
    kernel_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel_close)
    
    # Remove small noise in the background
    kernel_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel_open)
    
    # Assign mask to edges variable so the rest of the code works as expected
    edges = mask
    
    # 7. Detect contours on the solid mask
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    
    if not contours:
        raise ValueError("No contours detected.")
    
    # Find the largest contour which is likely the powder cone
    cone_contour = max(contours, key=cv2.contourArea)
    
    # 8. Identify Tip and Base Edges
    # The tip is the point with the minimum y coordinate
    tip_point = tuple(cone_contour[cone_contour[:, :, 1].argmin()][0])
    
    # The base can be approximated by finding the bounding rectangle, 
    # but more accurately, we find the lowest points on the left and right.
    # Get all points in the contour
    points = cone_contour[:, 0, :]
    
    # Sort points by y-coordinate (descending, so base is at the beginning)
    # We take the bottom 10% of points to find the left and right extremes
    max_y = np.max(points[:, 1])
    min_y = tip_point[1]
    height_pixels = max_y - min_y
    
    if height_pixels < 10:
        raise ValueError("Detected object is too flat to be a cone.")
        
    # Find points that are near the bottom (within 5% of max_y)
    bottom_points = points[points[:, 1] >= max_y - (0.05 * height_pixels)]
    
    if len(bottom_points) == 0:
        bottom_points = points
        
    left_base_point = tuple(bottom_points[bottom_points[:, 0].argmin()])
    right_base_point = tuple(bottom_points[bottom_points[:, 0].argmax()])
    
    # Determine central base point
    base_center_x = (left_base_point[0] + right_base_point[0]) // 2
    base_center_y = (left_base_point[1] + right_base_point[1]) // 2
    base_center = (base_center_x, base_center_y)
    
    # Refining height: distance from tip to the line connecting base points
    # For simplicity, we can use the vertical difference between tip and base center
    cone_h_pixels = base_center_y - tip_point[1]
    cone_diameter_pixels = right_base_point[0] - left_base_point[0]
    cone_radius_pixels = cone_diameter_pixels / 2.0
    
    if cone_radius_pixels == 0:
        raise ValueError("Invalid cone diameter detected.")

    # ============================================================
    # IMPROVED ANGLE CALCULATION: Line fit using all contour points
    # Uses concept from 3D fit: fit line to (radius, height) profile
    # More robust than 3-point approach as it uses all edge points
    # ============================================================

    axis_x = base_center_x
    tip_y = tip_point[1]

    profile_points = []

    for pt in cone_contour[:, 0, :]:
        dx = pt[0] - axis_x
        r = abs(dx)
        h = pt[1] - tip_y

        if r > 3 and h > 3 and h < cone_h_pixels * 0.95:
            profile_points.append([r, h])

    if len(profile_points) >= 10:
        profile_points = np.array(profile_points, dtype=np.float64)
        r_vals = profile_points[:, 0]
        h_vals = profile_points[:, 1]
        A = np.vstack([r_vals, np.ones(len(r_vals))]).T
        slope, intercept = np.linalg.lstsq(A, h_vals, rcond=None)[0]

        if slope > 0:
            angle_deg = math.degrees(math.atan(slope))
            cone_h_pixels_fit = slope * cone_radius_pixels + intercept
            cone_h_pixels = cone_h_pixels_fit
        else:
            angle_rad = math.atan(cone_h_pixels / cone_radius_pixels)
            angle_deg = math.degrees(angle_rad)
    else:
        angle_rad = math.atan(cone_h_pixels / cone_radius_pixels)
        angle_deg = math.degrees(angle_rad)
    
    # Convert to real-world units
    # Since we scaled the image, we adjust pixels_per_cm
    actual_pixels_per_cm = pixels_per_cm * scale_factor
    
    if pixels_per_cm != 1.0:
        height_cm = cone_h_pixels / actual_pixels_per_cm
        diameter_cm = cone_diameter_pixels / actual_pixels_per_cm
    else:
        # If no calibration provided, return pixel values of the original image as "units"
        height_cm = cone_h_pixels / scale_factor
        diameter_cm = cone_diameter_pixels / scale_factor
        
    # 9. Draw annotations on the image
    output_img = original_img.copy()
    
    # Draw contour
    cv2.drawContours(output_img, [cone_contour], -1, (0, 255, 0), 2)
    
    # Draw tip
    cv2.circle(output_img, tip_point, 5, (0, 0, 255), -1)
    
    # Draw base points
    cv2.circle(output_img, left_base_point, 5, (255, 0, 0), -1)
    cv2.circle(output_img, right_base_point, 5, (255, 0, 0), -1)
    
    # Draw height line
    cv2.line(output_img, tip_point, (tip_point[0], base_center_y), (0, 255, 255), 2)
    
    # Draw base line
    cv2.line(output_img, left_base_point, right_base_point, (255, 0, 255), 2)
    
    # Add text
    cv2.putText(output_img, f"Angle: {angle_deg:.2f} deg", (10, 30), 
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
    
    # Encode output image to base64
    _, buffer = cv2.imencode('.jpg', output_img)
    img_base64 = base64.b64encode(buffer).decode('utf-8')
    
    # Encode edge map for visualization
    _, edge_buffer = cv2.imencode('.jpg', edges)
    edges_base64 = base64.b64encode(edge_buffer).decode('utf-8')

    return {
        'height': float(round(height_cm, 2)),
        'diameter': float(round(diameter_cm, 2)),
        'angle': float(round(angle_deg, 2)),
        'processed_image': f"data:image/jpeg;base64,{img_base64}",
        'edge_image': f"data:image/jpeg;base64,{edges_base64}"
    }


# ============================================================
# PARTICLE SIZE ANALYSIS MODULE
# This module is independent from the Angle of Repose workflow
# ============================================================

def preprocess_for_particle_analysis(img):
    """
    Preprocess image for particle size detection.
    
    Args:
        img: OpenCV image (BGR format)
    
    Returns:
        cleaned: Binary image with preprocessed particles
    """
    # Convert to grayscale
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    
    # Apply Gaussian blur to reduce noise
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    
    # Apply thresholding (Otsu's method for automatic threshold)
    _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    
    # Morphological opening to remove small noise
    kernel = np.ones((3, 3), np.uint8)
    cleaned = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel)
    
    return cleaned


def detect_particles(cleaned_img):
    """
    Detect individual particles from cleaned binary image.
    
    Args:
        cleaned_img: Binary image with cleaned particles
    
    Returns:
        contours: List of detected particle contours
    """
    contours, _ = cv2.findContours(
        cleaned_img,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )
    return contours


def calculate_particle_metrics(contours, min_area_threshold=10):
    """
    Calculate metrics for each detected particle.
    Filters out noise by ignoring contours with area < min_area_threshold.
    
    Args:
        contours: List of detected particle contours
        min_area_threshold: Minimum area (in pixels) to consider a valid particle
    
    Returns:
        particles_data: List of dictionaries containing particle metrics
    """
    particles_data = []
    particle_id = 1
    
    for contour in contours:
        # Calculate area
        area = cv2.contourArea(contour)
        
        # Skip noise (contours with very small area)
        if area < min_area_threshold:
            continue
        
        # Calculate equivalent diameter from area
        # diameter = sqrt((4 * area) / pi)
        diameter_pixels = np.sqrt((4 * area) / np.pi)
        
        # Store particle data
        particles_data.append({
            'particle_id': particle_id,
            'contour': contour,
            'area_pixels': float(round(area, 2)),
            'diameter_pixels': float(round(diameter_pixels, 2))
        })
        
        particle_id += 1
    
    return particles_data


def convert_diameter_to_mm(particles_data, pixels_per_cm=None):
    """
    Convert particle diameters from pixels to millimeters if calibration exists.
    
    Args:
        particles_data: List of particle dictionaries
        pixels_per_cm: Calibration factor (pixels per centimeter)
    
    Returns:
        particles_data: Updated list with diameter in mm (if calibration available)
    """
    if pixels_per_cm is not None and pixels_per_cm > 0:
        pixels_per_mm = pixels_per_cm / 10.0  # Convert cm to mm
        for particle in particles_data:
            diameter_mm = particle['diameter_pixels'] / pixels_per_mm
            particle['diameter_mm'] = float(round(diameter_mm, 4))
    else:
        for particle in particles_data:
            particle['diameter_mm'] = None
    
    return particles_data


def create_particles_dataframe(particles_data):
    """
    Create a pandas DataFrame with particle information.
    
    Args:
        particles_data: List of particle dictionaries
    
    Returns:
        df: Pandas DataFrame with particle data
    """
    data_for_df = []
    
    for particle in particles_data:
        row = {
            'Particle ID': particle['particle_id'],
            'Area (pixels²)': particle['area_pixels'],
            'Diameter (pixels)': particle['diameter_pixels']
        }
        
        if particle['diameter_mm'] is not None:
            row['Diameter (mm)'] = particle['diameter_mm']
        
        data_for_df.append(row)
    
    df = pd.DataFrame(data_for_df)
    return df


def calculate_particle_statistics(particles_data):
    """
    Calculate summary statistics for particle sizes.
    
    Args:
        particles_data: List of particle dictionaries
    
    Returns:
        stats: Dictionary with particle statistics
    """
    if not particles_data:
        return {
            'total_count': 0,
            'average_diameter_pixels': 0,
            'min_diameter_pixels': 0,
            'max_diameter_pixels': 0,
            'median_diameter_pixels': 0,
            'average_diameter_mm': None,
            'min_diameter_mm': None,
            'max_diameter_mm': None,
            'median_diameter_mm': None
        }
    
    diameters_pixels = np.array([p['diameter_pixels'] for p in particles_data])
    
    stats = {
        'total_count': len(particles_data),
        'average_diameter_pixels': float(round(np.mean(diameters_pixels), 2)),
        'min_diameter_pixels': float(round(np.min(diameters_pixels), 2)),
        'max_diameter_pixels': float(round(np.max(diameters_pixels), 2)),
        'median_diameter_pixels': float(round(np.median(diameters_pixels), 2))
    }
    
    # Check if diameter_mm is available
    diameters_mm = [p['diameter_mm'] for p in particles_data if p['diameter_mm'] is not None]
    if diameters_mm:
        diameters_mm = np.array(diameters_mm)
        stats['average_diameter_mm'] = float(round(np.mean(diameters_mm), 4))
        stats['min_diameter_mm'] = float(round(np.min(diameters_mm), 4))
        stats['max_diameter_mm'] = float(round(np.max(diameters_mm), 4))
        stats['median_diameter_mm'] = float(round(np.median(diameters_mm), 4))
    
    return stats


def draw_particles_on_image(img, particles_data, scale_factor=1.0):
    """
    Draw particle bounding rectangles and IDs on the image.
    
    Args:
        img: Original image (BGR format)
        particles_data: List of particle dictionaries
        scale_factor: Scale factor used in preprocessing (to adjust coordinates back)
    
    Returns:
        annotated_img: Image with particles annotated
    """
    annotated_img = img.copy()
    
    # Define color for bounding boxes (green)
    box_color = (0, 255, 0)
    text_color = (0, 0, 255)  # Red for particle IDs
    
    for particle in particles_data:
        contour = particle['contour']
        particle_id = particle['particle_id']
        
        # Get bounding rectangle
        x, y, w, h = cv2.boundingRect(contour)
        
        # Draw bounding rectangle
        cv2.rectangle(annotated_img, (x, y), (x + w, y + h), box_color, 2)
        
        # Draw contour
        cv2.drawContours(annotated_img, [contour], 0, box_color, 1)
        
        # Draw particle ID at the center of bounding box
        text_x = x + w // 2
        text_y = y + h // 2
        cv2.putText(annotated_img, str(particle_id),
                    (text_x, text_y),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5, text_color, 1)
    
    return annotated_img


def generate_particle_histogram(particles_data, pixels_per_cm=None):
    """
    Generate histogram data for particle size distribution.
    
    Args:
        particles_data: List of particle dictionaries
        pixels_per_cm: Calibration factor (for mm conversion)
    
    Returns:
        histogram_data: Dictionary with histogram information
    """
    if not particles_data:
        return {'bins': [], 'frequencies': [], 'unit': 'pixels'}
    
    # Use diameter in mm if available, otherwise use pixels
    if pixels_per_cm is not None and particles_data[0].get('diameter_mm') is not None:
        diameters = np.array([p['diameter_mm'] for p in particles_data])
        unit = 'mm'
    else:
        diameters = np.array([p['diameter_pixels'] for p in particles_data])
        unit = 'pixels'
    
    # Create histogram
    counts, bin_edges = np.histogram(diameters, bins=10)
    bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2
    
    histogram_data = {
        'bins': [float(b) for b in bin_centers],
        'frequencies': [int(c) for c in counts],
        'unit': unit,
        'min_value': float(np.min(diameters)),
        'max_value': float(np.max(diameters))
    }
    
    return histogram_data


def process_particle_size_analysis(img, pixels_per_cm=None, min_area_threshold=10):
    """
    Main function for particle size determination analysis.
    
    Args:
        img: OpenCV image (BGR format)
        pixels_per_cm: Calibration factor for size conversion (optional)
        min_area_threshold: Minimum area to consider as valid particle
    
    Returns:
        result: Dictionary containing analysis results
    """
    try:
        # Step 1: Preprocess image
        cleaned = preprocess_for_particle_analysis(img)
        
        # Step 2: Detect particles
        contours = detect_particles(cleaned)
        
        if not contours:
            return {
                'error': 'No particles detected',
                'status': 'warning'
            }
        
        # Step 3: Calculate particle metrics
        particles_data = calculate_particle_metrics(contours, min_area_threshold)
        
        if not particles_data:
            return {
                'error': f'No valid particles found (area threshold: {min_area_threshold} pixels²)',
                'status': 'warning'
            }
        
        # Step 4: Convert to mm if calibration available
        particles_data = convert_diameter_to_mm(particles_data, pixels_per_cm)
        
        # Step 5: Calculate statistics
        stats = calculate_particle_statistics(particles_data)
        
        # Step 6: Create DataFrame
        df = create_particles_dataframe(particles_data)
        
        # Step 7: Draw particles on image
        annotated_img = draw_particles_on_image(img, particles_data)
        
        # Step 8: Generate histogram data
        histogram_data = generate_particle_histogram(particles_data, pixels_per_cm)
        
        # Step 9: Encode images to base64
        _, annotated_buffer = cv2.imencode('.jpg', annotated_img)
        annotated_base64 = base64.b64encode(annotated_buffer).decode('utf-8')
        
        _, cleaned_buffer = cv2.imencode('.jpg', cleaned)
        cleaned_base64 = base64.b64encode(cleaned_buffer).decode('utf-8')
        
        # Step 10: Convert DataFrame to CSV string
        csv_string = df.to_csv(index=False)
        
        return {
            'status': 'success',
            'particle_count': stats['total_count'],
            'statistics': stats,
            'dataframe': df.to_dict('records'),
            'csv_data': csv_string,
            'annotated_image': f"data:image/jpeg;base64,{annotated_base64}",
            'cleaned_image': f"data:image/jpeg;base64,{cleaned_base64}",
            'histogram': histogram_data
        }
        
    except Exception as e:
        return {
            'error': str(e),
            'status': 'error'
        }
