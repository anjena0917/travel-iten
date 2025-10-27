import json
import os
import requests
import subprocess
import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv

# Load environment variables from .env.local
load_dotenv(".env.local")

# Fetch API keys and secret key
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY")
PALM_API_KEY = os.getenv("PALM_API_KEY")
SECRET_KEY = os.getenv("SECRET_KEY")

# Initialize the app
app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
db = SQLAlchemy(app)
app.secret_key = SECRET_KEY  # Set the Flask app secret key


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(120), nullable=False)

    def __init__(self, name, email, password):
        self.name = name
        self.email = email
        self.password = bcrypt.hashpw(password.encode('utf8'), bcrypt.gensalt()).decode('utf8')

    def check_password(self, password):
        return bcrypt.checkpw(password.encode('utf8'), self.password.encode('utf8'))


with app.app_context():
    db.create_all()


def get_weather_data(api_key: str, location: str, start_date: str, end_date: str) -> dict:
    base_url = f"https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/{location}/{start_date}/{end_date}?unitGroup=metric&include=days&key={api_key}&contentType=json"
    
    try:
        response = requests.get(base_url)
        response.raise_for_status()  # Raise an exception for HTTP errors (4xx or 5xx status codes)
        return response.json()  # Return the weather data in JSON format
    
    except requests.exceptions.RequestException as e:
        print(f"Error occurred while fetching weather data: {e}")
        raise


def generate_itinerary_via_api(source, destination, start_date, end_date, no_of_days):
    """
    Calls the Gemini API to generate a travel itinerary using curl, saves the response to a file,
    and then reads the file to extract the itinerary.
    """
    # Prepare the curl command
    curl_command = [
        "curl", "-X", "POST", "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash-latest:generateContent?key=" + PALM_API_KEY,
        "-H", "Content-Type: application/json",
        "-d", json.dumps({
            "contents": [
                {
                    "parts": [
                        {
                            "text": f"Create a detailed travel itinerary from {source} to {destination} from {start_date} to {end_date} for {no_of_days} days."
                        }
                    ]
                }
            ]
        }),
        "-o", "output.json"  # Save the response to output.json
    ]

    try:
        # Execute the curl command
        subprocess.run(curl_command, check=True)

        # Read the output from the saved file
        with open("output.json", "r") as file:
            response_data = json.load(file)

        # Check if the response contains the expected data
        if 'candidates' in response_data:
            itinerary = response_data['candidates'][0]['content']['parts'][0]['text']
            return itinerary
        else:
            raise Exception("No itinerary returned from the API.")
    
    except subprocess.CalledProcessError as e:
        print(f"Error occurred while executing the curl command: {e}")
        raise
    except Exception as e:
        print(f"Error: {e}")
        raise


@app.route('/', methods=["GET", "POST"])
def index():
    """
    Renders the index.html template and processes form data for weather and itinerary.
    """
    if request.method == "POST":
        source = request.form.get("source")
        destination = request.form.get("destination")
        start_date = request.form.get("date")
        end_date = request.form.get("return")

        # Debug: Check if form data is being received correctly
        print(f"Form data: source={source}, destination={destination}, start_date={start_date}, end_date={end_date}")

        # Validate the form inputs
        if not source or not destination or not start_date or not end_date:
            flash("Please provide all the required fields.", "danger")
            return redirect(url_for("index"))

        try:
            # Convert date strings to datetime objects and calculate the number of days
            start_date_obj = datetime.datetime.strptime(start_date, "%Y-%m-%d")
            end_date_obj = datetime.datetime.strptime(end_date, "%Y-%m-%d")
            no_of_day = (end_date_obj - start_date_obj).days

            # Validate the date range
            if no_of_day < 0:
                flash("Return date should be greater than the travel date (Start date).", "danger")
                return redirect(url_for("index"))

        except ValueError as e:
            flash("Invalid date format. Please use YYYY-MM-DD.", "danger")
            return redirect(url_for("index"))

        # 1. Check weather data API
        try:
            print(f"Fetching weather data for {destination} from {start_date} to {end_date}")
            weather_data = get_weather_data(WEATHER_API_KEY, destination, start_date, end_date)
            print("Weather data received:", weather_data)  # Debug: Check weather API response
        except requests.exceptions.RequestException as e:
            flash(f"Error in retrieving weather data: {str(e)}", "danger")
            print(f"Weather API Error: {str(e)}")
            return redirect(url_for("index"))

        # 2. Generate itinerary via API
        try:
            print(f"Generating itinerary from {source} to {destination} from {start_date} to {end_date}")
            itinerary = generate_itinerary_via_api(source, destination, start_date, end_date, no_of_day)
            print("Itinerary generated:", itinerary)  # Debug: Check itinerary generation
        except Exception as e:
            flash("Error in generating the plan. Please try again later.", "danger")
            print(f"Itinerary Generation Error: {str(e)}")
            return redirect(url_for("index"))

        # If both weather data and itinerary are successful, render the dashboard
        if weather_data and itinerary:
            return render_template("dashboard.html", weather_data=weather_data, itinerary=itinerary)

    # If GET request, just render the index page
    return render_template('index.html')


@app.route("/about")
def about():
    """
    Renders the about.html template.
    """
    return render_template("about.html")


@app.route("/contact")
def contact():
    """
    Renders the contact.html template.
    """
    user_email = session.get('user_email', "Enter your email")
    user_name = session.get('user_name', "Enter your name")
    message = ''
    return render_template("contact.html", user_email=user_email, user_name=user_name, message=message)


@app.route("/login", methods=["GET", "POST"])
def login():
    """
    Handles the login functionality and renders the login.html template.
    """
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            session["user_id"] = user.id
            session["user_name"] = user.name
            session["user_email"] = user.email
            flash("Login successful.", "success")
            return redirect(url_for("index"))
        else:
            flash("Wrong email or password. Please try again or register now.", "danger")
            return redirect(url_for("login"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    """
    Logs the user out and redirects to the login page.
    """
    session.clear()
    flash("Logged out.", "info")
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    """
    Handles user registration and renders the register.html template.
    """
    if request.method == "POST":
        name = request.form.get("name")
        email = request.form.get("email")
        password = request.form.get("password")
        password2 = request.form.get("password2")
        if password == password2:
            existing_user = User.query.filter_by(email=email).first()
            if existing_user:
                flash("User already exists. Please log in.", "danger")
                return redirect("/login")
            else:
                user = User(name=name, email=email, password=password)
                db.session.add(user)
                db.session.commit()
                return redirect("/login")
        else:
            flash("Passwords do not match.", "danger")
            return redirect("/register")
    return render_template("register.html")


@app.route('/robots.txt')
def robots():
    return render_template('robots.txt')


@app.route("/sitemap.xml")
def r_sitemap():
    return sitemapper.generate()


@app.errorhandler(404)
def page_not_found(e):
    """
    Renders the 404.html template.
    """
    return render_template('404.html'), 404


@app.context_processor
def inject_now():
    """
    Injects the current time into the templates.
    """
    return {"now": datetime.datetime.now()}


if __name__ == '__main__':
    app.run(debug=True)

