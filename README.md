# Online Blood Donation Management System (Flask + MySQL)

## Features
- Donor management (register, update, delete)
- Hospital/Blood bank management with verification
- Blood inventory management
- Real-time blood requests with status
- Emergency flags and alerts (demo)
- Appointment scheduling
- City-wise blood availability search

## Setup
1. Create a MySQL database:
   ```sql
   CREATE DATABASE blood_db;
   ```

2. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Set environment variables (example):
   ```bash
   export DATABASE_URL="mysql+pymysql://root:password@localhost/blood_db"
   export SECRET_KEY="change-me"
   ```

4. Run the app:
   ```bash
   python app.py
   ```

5. Open the app:
   - http://127.0.0.1:5000/
   - If tables are not created, open `/init-db` once.

## Notes
- This is a simple full-stack demo for academic use.
- OTP/login can be added later if required.
