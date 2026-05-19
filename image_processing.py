import cv2
import numpy as np
import base64
import math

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
        
    # Calculate Angle of Repose
    # angle = arctan(h / r) in degrees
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
