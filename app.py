from flask import Flask, request, jsonify
import json
import os
import threading
from datetime import datetime

app = Flask(__name__)

# Path to the data file (placed in the same directory as this file)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, 'courses.json')

# Simple thread-safe lock for file IO operations
DATA_LOCK = threading.Lock()

# Allowed status values
ALLOWED_STATUSES = {"Not Started", "In Progress", "Completed"}

def ensure_data_file():
    """Ensure courses.json exists; create as empty list if missing."""
    if not os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, 'w', encoding='utf-8') as f:
                json.dump([], f)
        except Exception as e:
            # In a beginner app, print the error; in production, log properly
            print(f"Error creating data file '{DATA_FILE}': {e}")

def load_courses():
    """Load and return the list of courses from the JSON file."""
    try:
        with DATA_LOCK:
            with open(DATA_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
    except FileNotFoundError:
        # If file is missing for any reason, treat as empty
        return []
    except json.JSONDecodeError:
        # If JSON is corrupted, reset to empty list
        return []
    except Exception as e:
        # Propagate to caller for proper error handling
        raise

def save_courses(courses):
    """Save the list of courses to the JSON file."""
    try:
        with DATA_LOCK:
            with open(DATA_FILE, 'w', encoding='utf-8') as f:
                json.dump(courses, f, indent=2)
    except Exception as e:
        # Propagate to caller for proper error handling
        raise

def get_next_id(courses):
    """Compute the next auto-incremented id (starting at 1)."""
    if not courses:
        return 1
    return max((c.get('id', 0) for c in courses), default=0) + 1

def find_course(courses, course_id):
    """Find a course by id; return None if not found."""
    for c in courses:
        if c.get('id') == course_id:
            return c
    return None

def is_valid_date(date_str):
    """Validate date string format as YYYY-MM-DD."""
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
        return True
    except Exception:
        return False

def format_created_at():
    """Return a UTC timestamp string for created_at."""
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')

def error_response(message, status_code=400):
    """Helper to return a JSON error with a status code."""
    resp = jsonify({"error": message})
    resp.status_code = status_code
    return resp

# Ensure the data file exists on startup
ensure_data_file()

# 1) Create a new course: POST /api/courses
@app.route('/api/courses', methods=['POST'])
def create_course():
    payload = request.get_json(silent=True)
    if not payload:
        return error_response("Request must be JSON", 400)

    # Required fields
    required_fields = ["name", "description", "target_date", "status"]
    missing = [f for f in required_fields if f not in payload]
    if missing:
        return error_response(f"Missing required field(s): {', '.join(missing)}", 400)

    name = payload.get('name')
    description = payload.get('description')
    target_date = payload.get('target_date')
    status = payload.get('status')

    # Basic validations
    if not isinstance(name, str) or not name.strip():
        return error_response("Field 'name' must be a non-empty string", 400)
    if not isinstance(description, str) or not description.strip():
        return error_response("Field 'description' must be a non-empty string", 400)
    if not isinstance(target_date, str) or not is_valid_date(target_date):
        return error_response("Field 'target_date' must be a valid date in YYYY-MM-DD format", 400)
    if status not in ALLOWED_STATUSES:
        return error_response("Invalid status. Allowed values: Not Started, In Progress, Completed", 400)

    # Load existing courses
    try:
        courses = load_courses()
    except Exception as e:
        return error_response(f"Error reading data: {e}", 500)

    new_id = get_next_id(courses)
    created_at = format_created_at()

    course = {
        "id": new_id,
        "name": name.strip(),
        "description": description.strip(),
        "target_date": target_date,
        "status": status,
        "created_at": created_at
    }

    courses.append(course)

    try:
        save_courses(courses)
    except Exception as e:
        return error_response(f"Error writing data: {e}", 500)

    return jsonify(course), 201

# 2) Get all courses: GET /api/courses
@app.route('/api/courses', methods=['GET'])
def get_all_courses():
    try:
        courses = load_courses()
    except Exception as e:
        return error_response(f"Error reading data: {e}", 500)
    return jsonify(courses), 200

# 3) Get a specific course
#    - Primary route: GET /api/courses/<id>
@app.route('/api/courses/<int:course_id>', methods=['GET'])
def get_course_by_id(course_id):
    try:
        courses = load_courses()
    except Exception as e:
        return error_response(f"Error reading data: {e}", 500)

    course = find_course(courses, course_id)
    if not course:
        return error_response("Course not found", 404)
    return jsonify(course), 200

# 3b) Optional: Support GET /api/courses/ with query parameter id
#     Example: GET /api/courses/?id=1
@app.route('/api/courses/', methods=['GET'])
def get_course_by_query():
    course_id_param = request.args.get('id')
    if not course_id_param:
        return error_response("Missing query parameter 'id'", 400)
    try:
        cid = int(course_id_param)
    except ValueError:
        return error_response("Query parameter 'id' must be an integer", 400)

    try:
        courses = load_courses()
    except Exception as e:
        return error_response(f"Error reading data: {e}", 500)

    course = find_course(courses, cid)
    if not course:
        return error_response("Course not found", 404)
    return jsonify(course), 200

# 4) Update a course: PUT /api/courses
@app.route('/api/courses', methods=['PUT'])
def update_course():
    payload = request.get_json(silent=True)
    if not payload:
        return error_response("Request must be JSON", 400)

    if 'id' not in payload:
        return error_response("Missing required field: id", 400)

    course_id = payload.get('id')
    if not isinstance(course_id, int) or course_id <= 0:
        return error_response("Field 'id' must be a positive integer", 400)

    allowed_updates = {"name", "description", "target_date", "status"}
    updates = {k: v for k, v in payload.items() if k in allowed_updates}
    if not updates:
        return error_response("No valid fields provided for update", 400)

    if 'name' in updates:
        if not isinstance(updates['name'], str) or not updates['name'].strip():
            return error_response("Field 'name' must be a non-empty string", 400)
    if 'description' in updates:
        if not isinstance(updates['description'], str) or not updates['description'].strip():
            return error_response("Field 'description' must be a non-empty string", 400)
    if 'target_date' in updates:
        if not isinstance(updates['target_date'], str) or not is_valid_date(updates['target_date']):
            return error_response("Field 'target_date' must be a valid date in YYYY-MM-DD format", 400)
    if 'status' in updates:
        if updates['status'] not in ALLOWED_STATUSES:
            return error_response("Invalid status. Allowed values: Not Started, In Progress, Completed", 400)

    try:
        courses = load_courses()
    except Exception as e:
        return error_response(f"Error reading data: {e}", 500)

    course = find_course(courses, course_id)
    if not course:
        return error_response("Course not found", 404)

    # Apply updates
    if 'name' in updates:
        course['name'] = updates['name'].strip()
    if 'description' in updates:
        course['description'] = updates['description'].strip()
    if 'target_date' in updates:
        course['target_date'] = updates['target_date']
    if 'status' in updates:
        course['status'] = updates['status']

    try:
        save_courses(courses)
    except Exception as e:
        return error_response(f"Error writing data: {e}", 500)

    return jsonify(course), 200

# 5) Delete a course: DELETE /api/courses
@app.route('/api/courses', methods=['DELETE'])
def delete_course():
    payload = request.get_json(silent=True)
    if not payload:
        return error_response("Request must be JSON", 400)

    if 'id' not in payload:
        return error_response("Missing required field: id", 400)

    course_id = payload.get('id')
    if not isinstance(course_id, int) or course_id <= 0:
        return error_response("Field 'id' must be a positive integer", 400)

    try:
        courses = load_courses()
    except Exception as e:
        return error_response(f"Error reading data: {e}", 500)

    course = find_course(courses, course_id)
    if not course:
        return error_response("Course not found", 404)

    # Remove the course by id
    courses = [c for c in courses if c.get('id') != course_id]

    try:
        save_courses(courses)
    except Exception as e:
        return error_response(f"Error writing data: {e}", 500)

    return jsonify({"message": "Course deleted", "id": course_id}), 200

# Optional health check endpoint (not required by the spec, but handy)
@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok"}), 200

if __name__ == '__main__':
    # Run the Flask development server
    app.run(debug=True)