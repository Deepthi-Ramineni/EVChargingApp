from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from flask_cors import CORS
import sqlite3
import os
from datetime import datetime
import json
import random
import requests

app = Flask(__name__)
app.secret_key = 'ev_charging_secret_key_2024'
CORS(app)

DATABASE = 'ev_charging.db'

# TomTom API Key (from GitHub repo)
TOMTOM_API_KEY = 'btVdXlLhF1rgfMqkkAZv8aWClICR4ruk'

# Open Charge Map API - Get free key at https://openchargemap.org/site/develop/api
# Set via environment variable or replace with your key
OPENCHARGE_API_KEY = os.environ.get('OPENCHARGE_API_KEY', 'bbc2ab10-b19b-4be8-9b21-cfd03c9a4d52')

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # Users table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user'
        )
    ''')

    # Stations table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS stations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            address TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            total_slots INTEGER NOT NULL,
            available_slots INTEGER NOT NULL,
            charger_type TEXT NOT NULL,
            price_per_hour REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            owner_id INTEGER,
            approved INTEGER DEFAULT 0,
            FOREIGN KEY (owner_id) REFERENCES users (id)
        )
    ''')

    # Slots table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS slots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            station_id INTEGER NOT NULL,
            slot_number INTEGER NOT NULL,
            is_available INTEGER DEFAULT 1,
            FOREIGN KEY (station_id) REFERENCES stations (id)
        )
    ''')

    # Bookings table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            station_id INTEGER NOT NULL,
            slot_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'confirmed',
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (station_id) REFERENCES stations (id),
            FOREIGN KEY (slot_id) REFERENCES slots (id)
        )
    ''')

    conn.commit()

    

# Routes

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login')
def login_page():
    return render_template('login.html')

@app.route('/station')
def station_page():
    return render_template('station.html')

@app.route('/bookings')
def bookings_page():
    return render_template('bookings.html')

@app.route('/owner')
def owner_page():
    return render_template('owner.html')

@app.route('/admin')
def admin_page():
    return render_template('admin.html')

# API Routes

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    conn = get_db()
    cursor = conn.cursor()

    try:
        cursor.execute("INSERT INTO users (name, email, password, role) VALUES (?, ?, ?, ?)",
                      (data['name'], data['email'], data['password'], data['role']))
        conn.commit()
        return jsonify({'success': True, 'message': 'Registration successful'})
    except sqlite3.IntegrityError:
        return jsonify({'success': False, 'message': 'Email already registered'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
    finally:
        conn.close()

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM users WHERE email = ? AND password = ?",
                  (data['email'], data['password']))
    user = cursor.fetchone()
    conn.close()

    if user:
        session['user_id'] = user['id']
        session['user_name'] = user['name']
        session['user_role'] = user['role']
        return jsonify({'success': True, 'user': {
            'id': user['id'],
            'name': user['name'],
            'email': user['email'],
            'role': user['role']
        }})
    else:
        return jsonify({'success': False, 'message': 'Invalid credentials'})

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'success': True})

@app.route('/api/check-session', methods=['GET'])
def check_session():
    if 'user_id' in session:
        return jsonify({'logged_in': True, 'user': {
            'id': session['user_id'],
            'name': session['user_name'],
            'role': session['user_role']
        }})
    return jsonify({'logged_in': False})

@app.route('/api/stations', methods=['GET'])
def get_stations():
    """Get EV stations - TomTom for Hyderabad/Telangana, sample data for rest of India"""
    # Get real stations from TomTom API for Hyderabad/Telangana
    hyderabad_stations = get_tomtom_hyderabad_stations()

    # Get sample stations for other cities
    sample_stations = get_sample_stations_data()

    # Combine both
    all_stations = hyderabad_stations + sample_stations
    return jsonify(all_stations)

def get_tomtom_hyderabad_stations():
    """Fetch real EV stations from TomTom API for Hyderabad and Telangana"""
    import requests

    # TomTom Category Search API for EV charging stations
    base_url = "https://api.tomtom.com/search/2/categorySearch/electric%20vehicle%20station.json"

    # Multiple search points to cover all areas of Hyderabad
    search_points = [
        {'lat': 17.3850, 'lon': 78.4867, 'radius': 30000},  # Central Hyderabad
        {'lat': 17.4940, 'lon': 78.3922, 'radius': 25000},  # North Hyderabad (Kukatpally, Miyapur)
        {'lat': 17.3200, 'lon': 78.5500, 'radius': 20000},  # South/East (Shamshabad Airport area)
        {'lat': 17.4400, 'lon': 78.3500, 'radius': 20000},  # West (Gachibowli, Hitec City)
        {'lat': 17.4500, 'lon': 78.4200, 'radius': 20000},  # Jubilee Hills, Banjara Hills area
    ]

    all_results = []
    seen_ids = set()

    for point in search_points:
        params = {
            'key': TOMTOM_API_KEY,
            'lat': point['lat'],
            'lon': point['lon'],
            'radius': point['radius'],
            'limit': 50
        }

        try:
            response = requests.get(base_url, params=params, timeout=30)
            response.raise_for_status()
            data = response.json()

            results = data.get('results', [])
            for item in results:
                station_id = item.get('id', '')
                if station_id not in seen_ids:
                    seen_ids.add(station_id)
                    all_results.append(item)
        except Exception as e:
            print(f"Error fetching from {point}: {e}")
            continue

    stations = []

    for item in all_results:
        poi = item.get('poi', {})
        address = item.get('address', {})
        position = item.get('position', {})

        # Extract charger info
        charging_details = poi.get('chargingPark', {})
        connectors = charging_details.get('connectors', [])

        charger_types = []
        power = 0
        for conn in connectors:
            conn_type = conn.get('connectorType', 'Unknown')
            # Clean up connector type name
            conn_type = conn_type.replace('IEC62196Type2', '').replace('Outlet', '').replace('CableAttached', '').replace('CCS', 'CCS').replace('DC', 'DC')
            if conn_type:
                charger_types.append(conn_type)
            if conn.get('ratedPowerKW'):
                power = max(power, conn.get('ratedPowerKW', 0))

        # Format address
        address_str = address.get('freeformAddress', '')
        if not address_str:
            address_str = f"{address.get('streetName', '')}, {address.get('municipality', 'Hyderabad')}"

        # Generate realistic number of slots based on station importance
        # Major stations like Tata Power, Jio-bp, ChargeZone get more slots
        station_name = poi.get('name', '').lower()
        if any(x in station_name for x in ['tata', 'reliance', 'jio', 'bp', 'chargezone', 'fortum', 'shell']):
            total_slots = random.randint(4, 8)  # Major charging networks
        elif any(x in station_name for x in ['ather', 'mahindra', 'ev']):
            total_slots = random.randint(3, 6)  # Mid-size operators
        else:
            total_slots = random.randint(2, 4)  # Regular stations

        # Calculate available slots (some may be booked)
        available = random.randint(1, total_slots)

        # Set color based on availability
        if available == 0:
            color = 'red'
        elif available == total_slots:
            color = 'green'
        else:
            color = 'yellow'

        station = {
            'id': f"tomtom_{item.get('id', '')[:15]}",
            'name': poi.get('name', 'EV Charging Station'),
            'address': address_str,
            'latitude': position.get('lat', 0),
            'longitude': position.get('lon', 0),
            'total_slots': total_slots,
            'available_slots': available,
            'charger_type': ', '.join(set(charger_types)) if charger_types else 'AC/DC',
            'price_per_hour': round(random.uniform(50, 150), 2),
            'status': 'active',
            'color': color
        }
        stations.append(station)

    print(f"Fetched {len(stations)} real stations from TomTom for Hyderabad/Telangana")
    return stations

def get_opencharge_stations():
    """Fetch real EV stations from Open Charge Map API"""
    import requests

    # Open Charge Map API endpoint
    base_url = "https://api.openchargemap.io/v3/poi/"

    # Parameters for India (country code IN)
    params = {
        'output': 'json',
        'countrycode': 'IN',  # India
        'maxresults': 200,    # Get up to 200 stations
        'compact': 'true',
        'verbose': 'false',
        'key': OPENCHARGE_API_KEY
    }

    response = requests.get(base_url, params=params, timeout=30)
    response.raise_for_status()
    data = response.json()

    stations = []
    for item in data:
        # Extract location data
        address = item.get('AddressInfo', {})
        lat = address.get('Latitude')
        lon = address.get('Longitude')

        if not lat or not lon:
            continue

        # Get charger types
        connections = item.get('Connections', [])
        charger_types = []
        for conn in connections:
            conn_type = conn.get('ConnectionType', {})
            if conn_type:
                charger_types.append(conn_type.get('Title', 'Unknown'))

        # Get power if available
        power = 0
        if connections:
            for conn in connections:
                if conn.get('PowerKW'):
                    power = max(power, conn.get('PowerKW', 0))

        # Format address
        address_str = ''
        if address.get('AddressLine1'):
            address_str = address.get('AddressLine1', '')
        if address.get('Town'):
            address_str += f", {address.get('Town')}"
        if address.get('StateOrProvince'):
            address_str += f", {address.get('StateOrProvince')}"

        station = {
            'id': item.get('ID'),
            'name': address.get('Title', 'EV Charging Station'),
            'address': address_str,
            'latitude': lat,
            'longitude': lon,
            'total_slots': len(connections) if connections else 1,
            'available_slots': random.randint(0, max(1, len(connections) if connections else 1)),
            'charger_type': ', '.join(set(charger_types)) if charger_types else 'Unknown',
            'price_per_hour': round(random.uniform(50, 150), 2),  # Estimate price in INR
            'status': 'active'
        }
        stations.append(station)

    return jsonify(stations)

@app.route('/api/osm-stations', methods=['GET'])
def get_osm_stations():
    """Get OSM stations - fallback"""
    return jsonify(get_sample_stations_data())

def get_sample_stations():
    """Get EV stations data for all major Indian cities"""
    import random

    # Major Indian cities with their areas and coordinates
    cities_data = [
        # Hyderabad (existing)
        {'city': 'Hyderabad', 'lat': 17.3850, 'lon': 78.4867, 'areas': [
            {'name': 'Hitech City', 'lat': 17.4474, 'lng': 78.3762},
            {'name': 'Cyber Towers', 'lat': 17.4495, 'lng': 78.3745},
            {'name': 'Mindspace', 'lat': 17.4520, 'lng': 78.3680},
            {'name': 'Gachibowli', 'lat': 17.4401, 'lng': 78.3489},
            {'name': 'Banjara Hills', 'lat': 17.4126, 'lng': 78.4482},
            {'name': 'Jubilee Hills', 'lat': 17.4312, 'lng': 78.4084},
            {'name': 'Madhapur', 'lat': 17.4512, 'lng': 78.3918},
            {'name': 'Kukatpally', 'lat': 17.4850, 'lng': 78.4150},
            {'name': 'Secunderabad', 'lat': 17.4329, 'lng': 78.5012},
            {'name': 'Begumpet', 'lat': 17.4375, 'lng': 78.4635},
        ]},
        # Mumbai
        {'city': 'Mumbai', 'lat': 19.0760, 'lon': 72.8777, 'areas': [
            {'name': 'Bandra Kurla Complex', 'lat': 19.0590, 'lng': 72.8650},
            {'name': 'Powai', 'lat': 19.1170, 'lng': 72.9100},
            {'name': 'Andheri East', 'lat': 19.1197, 'lng': 72.8468},
            {'name': 'Andheri West', 'lat': 19.1365, 'lng': 72.8299},
            {'name': 'Malad', 'lat': 19.1861, 'lng': 72.8400},
            {'name': ' Goregaon', 'lat': 19.1649, 'lng': 72.8490},
            {'name': 'Juhu', 'lat': 19.0963, 'lng': 72.8275},
            {'name': 'Worli', 'lat': 18.9984, 'lng': 72.8176},
            {'name': 'Lower Parel', 'lat': 18.9966, 'lng': 72.8257},
            {'name': 'Nariman Point', 'lat': 18.9350, 'lng': 72.8275},
            {'name': 'Marine Drive', 'lat': 18.9438, 'lng': 72.8234},
            {'name': 'Colaba', 'lat': 18.9068, 'lng': 72.8081},
            {'name': 'CST', 'lat': 18.9403, 'lng': 72.8356},
            {'name': 'Dadar', 'lat': 19.0176, 'lng': 72.8422},
            {'name': 'Kurla', 'lat': 19.0653, 'lng': 72.8785},
        ]},
        # Delhi
        {'city': 'Delhi', 'lat': 28.7041, 'lon': 77.1025, 'areas': [
            {'name': 'Connaught Place', 'lat': 28.6315, 'lng': 77.2197},
            {'name': 'Nehru Place', 'lat': 28.5492, 'lng': 77.2561},
            {'name': 'Saket', 'lat': 28.5244, 'lng': 77.2068},
            {'name': 'Dwarka', 'lat': 28.5921, 'lng': 77.0460},
            {'name': 'Rohini', 'lat': 28.7408, 'lng': 77.0853},
            {'name': 'Pitampura', 'lat': 28.6918, 'lng': 77.1366},
            {'name': 'Janakpuri', 'lat': 28.6215, 'lng': 77.0788},
            {'name': 'Rajouri Garden', 'lat': 28.6519, 'lng': 77.1193},
            {'name': 'Karol Bagh', 'lat': 28.6517, 'lng': 77.1892},
            {'name': 'Lajpat Nagar', 'lat': 28.5667, 'lng': 77.2394},
            {'name': 'Greater Kailash', 'lat': 28.5571, 'lng': 77.2368},
            {'name': 'Hauz Khas', 'lat': 28.5494, 'lng': 77.2001},
            {'name': 'Vasant Kunj', 'lat': 28.5200, 'lng': 77.1615},
            {'name': 'Aerocity', 'lat': 28.5727, 'lng': 77.1199},
            {'name': 'IGI Airport', 'lat': 28.5662, 'lng': 77.1032},
        ]},
        # Bangalore
        {'city': 'Bangalore', 'lat': 12.9716, 'lon': 77.5946, 'areas': [
            {'name': 'MG Road', 'lat': 12.9751, 'lng': 77.6060},
            {'name': 'Indiranagar', 'lat': 12.9784, 'lng': 77.6408},
            {'name': 'Koramangala', 'lat': 12.9352, 'lng': 77.6245},
            {'name': 'HSR Layout', 'lat': 12.9121, 'lng': 77.6446},
            {'name': 'Whitefield', 'lat': 12.9698, 'lng': 77.7499},
            {'name': 'Electronic City', 'lat': 12.8456, 'lng': 77.6603},
            {'name': 'Marathahalli', 'lat': 12.9591, 'lng': 77.7014},
            {'name': 'JP Nagar', 'lat': 12.9150, 'lng': 77.5846},
            {'name': 'Jayanagar', 'lat': 12.9250, 'lng': 77.5833},
            {'name': 'Banashankari', 'lat': 12.9247, 'lng': 77.5454},
            {'name': 'Malleswaram', 'lat': 13.0033, 'lng': 77.5960},
            {'name': 'Yeshwantpur', 'lat': 13.0282, 'lng': 77.5385},
            {'name': 'Hebbal', 'lat': 13.0358, 'lng': 77.5970},
            {'name': 'Yelahanka', 'lat': 13.1007, 'lng': 77.5964},
            {'name': 'Kempegowda Airport', 'lat': 13.1979, 'lng': 77.7063},
        ]},
        # Chennai
        {'city': 'Chennai', 'lat': 13.0827, 'lon': 80.2707, 'areas': [
            {'name': 'Anna Nagar', 'lat': 13.0839, 'lng': 80.2696},
            {'name': 'T Nagar', 'lat': 13.0418, 'lng': 80.2471},
            {'name': 'Mylapore', 'lat': 13.0336, 'lng': 80.2727},
            {'name': 'Nungambakkam', 'lat': 13.0567, 'lng': 80.2523},
            {'name': 'Alwarpet', 'lat': 13.0568, 'lng': 80.2529},
            {'name': 'Asiad Village', 'lat': 13.0615, 'lng': 80.2265},
            {'name': 'OMR', 'lat': 12.9173, 'lng': 80.2472},
            {'name': 'Thoraipakkam', 'lat': 12.9428, 'lng': 80.2347},
            {'name': 'Sholinganallur', 'lat': 12.9173, 'lng': 80.2256},
            {'name': 'Siruseri', 'lat': 12.8251, 'lng': 80.2304},
            {'name': 'Tambaram', 'lat': 12.9248, 'lng': 80.1368},
            {'name': 'Chromepet', 'lat': 12.9491, 'lng': 80.1465},
            {'name': 'Guindy', 'lat': 13.0067, 'lng': 80.2123},
            {'name': 'Porur', 'lat': 13.0574, 'lng': 80.1573},
            {'name': 'Poonamallee', 'lat': 13.0466, 'lng': 80.1035},
        ]},
        # Kolkata
        {'city': 'Kolkata', 'lat': 22.5726, 'lon': 88.3639, 'areas': [
            {'name': 'Park Street', 'lat': 22.5524, 'lng': 88.3577},
            {'name': 'Salt Lake', 'lat': 22.5860, 'lng': 88.3966},
            {'name': 'New Town', 'lat': 22.5765, 'lng': 88.4653},
            {'name': 'Bhowanipore', 'lat': 22.5171, 'lng': 88.3519},
            {'name': 'Gariahat', 'lat': 22.5123, 'lng': 88.3626},
            {'name': 'Ruby', 'lat': 22.5076, 'lng': 88.3698},
            {'name': 'Rajarhat', 'lat': 22.5890, 'lng': 88.4495},
            {'name': 'Baguiati', 'lat': 22.5950, 'lng': 88.4271},
            {'name': 'Kestopur', 'lat': 22.5892, 'lng': 88.4106},
            {'name': 'Ultadanga', 'lat': 22.5875, 'lng': 88.3713},
            {'name': 'Howrah', 'lat': 22.5958, 'lng': 88.2937},
            {'name': 'Behala', 'lat': 22.5091, 'lng': 88.3103},
            {'name': 'Garia', 'lat': 22.4706, 'lng': 88.3775},
            {'name': 'Baranagar', 'lat': 22.6437, 'lng': 88.3633},
            {'name': 'Dum Dum', 'lat': 22.6218, 'lng': 88.3927},
        ]},
        # Pune
        {'city': 'Pune', 'lat': 18.5204, 'lon': 73.8567, 'areas': [
            {'name': 'Koregaon Park', 'lat': 18.5362, 'lng': 73.9105},
            {'name': 'Khadki', 'lat': 18.5647, 'lng': 73.9657},
            {'name': 'Shivaji Nagar', 'lat': 18.5312, 'lng': 73.8682},
            {'name': 'Viman Nagar', 'lat': 18.5682, 'lng': 73.9191},
            {'name': 'Kalyani Nagar', 'lat': 18.5513, 'lng': 73.9083},
            {'name': 'Yerwada', 'lat': 18.5498, 'lng': 73.8893},
            {'name': 'Aundh', 'lat': 18.5642, 'lng': 73.8070},
            {'name': 'Baner', 'lat': 18.5714, 'lng': 73.7935},
            {'name': 'Balewadi', 'lat': 18.5763, 'lng': 73.7709},
            {'name': 'Hinjewadi', 'lat': 18.5997, 'lng': 73.7383},
            {'name': 'Wakad', 'lat': 18.5996, 'lng': 73.7653},
            {'name': 'Pimple Saudagar', 'lat': 18.5985, 'lng': 73.7879},
            {'name': 'Pimple Nilakh', 'lat': 18.5907, 'lng': 73.8011},
            {'name': 'Sangvi', 'lat': 18.5906, 'lng': 73.8122},
            {'name': 'Lohegaon', 'lat': 18.6479, 'lng': 73.8734},
        ]},
        # Ahmedabad
        {'city': 'Ahmedabad', 'lat': 23.0225, 'lon': 72.5714, 'areas': [
            {'name': 'SG Highway', 'lat': 23.0254, 'lng': 72.5063},
            {'name': 'Prahlad Nagar', 'lat': 23.0143, 'lng': 72.5176},
            {'name': 'Bodakdev', 'lat': 23.0421, 'lng': 72.5289},
            {'name': 'Vastrapur', 'lat': 23.0365, 'lng': 72.5157},
            {'name': 'Thaltej', 'lat': 23.0523, 'lng': 72.5034},
            {'name': 'Gurukul', 'lat': 23.0446, 'lng': 72.5496},
            {'name': 'Navrangpura', 'lat': 23.0335, 'lng': 72.5578},
            {'name': 'Satellite', 'lat': 23.0282, 'lng': 72.5115},
            {'name': 'Bopal', 'lat': 22.9984, 'lng': 72.4654},
            {'name': 'Shela', 'lat': 22.9923, 'lng': 72.4976},
            {'name': 'Science City', 'lat': 23.0769, 'lng': 72.5026},
            {'name': 'Gota', 'lat': 23.0722, 'lng': 72.5501},
            {'name': 'Maninagar', 'lat': 23.0736, 'lng': 72.5887},
            {'name': 'Naroda', 'lat': 23.0739, 'lng': 72.6539},
            {'name': 'Airport', 'lat': 23.0738, 'lng': 72.6345},
        ]},
        # Jaipur
        {'city': 'Jaipur', 'lat': 26.9124, 'lon': 75.7873, 'areas': [
            {'name': 'MI Road', 'lat': 26.9196, 'lng': 75.7878},
            {'name': 'C Scheme', 'lat': 26.8949, 'lng': 75.7923},
            {'name': 'Vaishali Nagar', 'lat': 26.8877, 'lng': 75.7217},
            {'name': 'Malviya Nagar', 'lat': 26.8537, 'lng': 75.8266},
            {'name': 'JLN Marg', 'lat': 26.8715, 'lng': 75.7755},
            {'name': 'Sanganer', 'lat': 26.8125, 'lng': 75.7868},
            {'name': 'Raja Park', 'lat': 26.8923, 'lng': 75.8027},
            {'name': 'Bapu Nagar', 'lat': 26.8654, 'lng': 75.8138},
            {'name': 'Mansarovar', 'lat': 26.8367, 'lng': 75.7648},
            {'name': 'Pratap Nagar', 'lat': 26.8389, 'lng': 75.8314},
            {'name': 'Sodala', 'lat': 26.8934, 'lng': 75.7467},
            {'name': 'Vidyadhar Nagar', 'lat': 26.9201, 'lng': 75.7525},
            {'name': ' Khatipura', 'lat': 26.9023, 'lng': 75.7085},
            {'name': 'Airport', 'lat': 26.8242, 'lng': 75.8064},
            {'name': 'Sitapura', 'lat': 26.7813, 'lng': 75.8603},
        ]},
        # Surat
        {'city': 'Surat', 'lat': 21.1702, 'lon': 72.8311, 'areas': [
            {'name': 'Adajan', 'lat': 21.1645, 'lng': 72.7659},
            {'name': 'Katargam', 'lat': 21.2403, 'lng': 72.8630},
            {'name': 'Varachha', 'lat': 21.2387, 'lng': 72.8543},
            {'name': 'Sarthana', 'lat': 21.2670, 'lng': 72.9082},
            {'name': 'Nanpura', 'lat': 21.1898, 'lng': 72.8280},
            {'name': 'Ghod Dod Road', 'lat': 21.1761, 'lng': 72.8420},
            {'name': 'Athwa Lines', 'lat': 21.1893, 'lng': 72.8208},
            {'name': 'Piplod', 'lat': 21.1413, 'lng': 72.7896},
            {'name': 'Dumas Road', 'lat': 21.1139, 'lng': 72.7136},
            {'name': 'Udhna', 'lat': 21.1918, 'lng': 72.8528},
            {'name': 'Bamroli', 'lat': 21.2093, 'lng': 72.7760},
            {'name': 'Pandesara', 'lat': 21.1784, 'lng': 72.8619},
            {'name': 'Kamrej', 'lat': 21.2692, 'lng': 72.8955},
            {'name': 'Majura Gate', 'lat': 21.2081, 'lng': 72.8395},
            {'name': 'Airport', 'lat': 21.1144, 'lng': 72.7420},
        ]},
    ]

    charger_types = ['DC Fast', 'AC Type 2', 'AC/DC Fast', 'Type 2', 'CCS', 'CHAdeMO']
    operators = ['Tata Power', 'EVify', 'ChargePoint', 'Statigma', 'Volttic', 'Orange Auto', 'Fortum', 'ABB', 'EESL', 'Powerica']

    stations = []
    station_id = 1

    for city_data in cities_data:
        city = city_data['city']
        for area in city_data['areas']:
            # Generate 3-5 stations per area for better coverage
            num_stations = random.randint(3, 5)
            for i in range(num_stations):
                # Add small random offset for multiple stations in same area
                lat = area['lat'] + random.uniform(-0.012, 0.012)
                lon = area['lng'] + random.uniform(-0.012, 0.012)

                total_slots = random.randint(2, 10)
                available_slots = random.randint(1, max(1, total_slots))
                charger_type = random.choice(charger_types)

                if 'fast' in charger_type.lower() or 'dc' in charger_type.lower() or 'ccs' in charger_type.lower():
                    price = random.randint(15, 30)
                else:
                    price = random.randint(8, 18)

                if available_slots == total_slots:
                    color = 'green'
                elif available_slots > 0:
                    color = 'yellow'
                else:
                    color = 'red'

                stations.append({
                    'id': f'india_{station_id}',
                    'name': f'{area["name"]} EV Station {i+1}',
                    'address': f'{area["name"]}, {city}',
                    'latitude': lat,
                    'longitude': lon,
                    'total_slots': total_slots,
                    'available_slots': available_slots,
                    'charger_type': charger_type,
                    'price_per_hour': price,
                    'status': 'active',
                    'color': color,
                    'operator': random.choice(operators),
                })
                station_id += 1

    return jsonify(stations)

# Helper function to get sample stations data as list (not JSON response)
def get_sample_stations_data():
    """Get sample stations data - for all cities EXCEPT Hyderabad (which uses TomTom)"""
    import random

    # All cities EXCEPT Hyderabad - Hyderabad uses TomTom API for real data
    cities_data = [
        {'city': 'Mumbai', 'lat': 19.0760, 'lon': 72.8777, 'areas': [
            {'name': 'Bandra Kurla Complex', 'lat': 19.0590, 'lng': 72.8650},
            {'name': 'Powai', 'lat': 19.1170, 'lng': 72.9100},
            {'name': 'Andheri East', 'lat': 19.1197, 'lng': 72.8468},
            {'name': 'Andheri West', 'lat': 19.1365, 'lng': 72.8299},
            {'name': 'Malad', 'lat': 19.1861, 'lng': 72.8400},
            {'name': 'Goregaon', 'lat': 19.1649, 'lng': 72.8490},
            {'name': 'Juhu', 'lat': 19.0963, 'lng': 72.8275},
            {'name': 'Worli', 'lat': 18.9984, 'lng': 72.8176},
            {'name': 'Lower Parel', 'lat': 18.9966, 'lng': 72.8257},
            {'name': 'Nariman Point', 'lat': 18.9350, 'lng': 72.8275},
        ]},
        {'city': 'Delhi', 'lat': 28.7041, 'lon': 77.1025, 'areas': [
            {'name': 'Connaught Place', 'lat': 28.6315, 'lng': 77.2197},
            {'name': 'Nehru Place', 'lat': 28.5492, 'lng': 77.2561},
            {'name': 'Saket', 'lat': 28.5244, 'lng': 77.2068},
            {'name': 'Dwarka', 'lat': 28.5921, 'lng': 77.0460},
            {'name': 'Rohini', 'lat': 28.7408, 'lng': 77.0853},
            {'name': 'Janakpuri', 'lat': 28.6215, 'lng': 77.0788},
            {'name': 'Karol Bagh', 'lat': 28.6517, 'lng': 77.1892},
            {'name': 'Lajpat Nagar', 'lat': 28.5667, 'lng': 77.2394},
        ]},
        {'city': 'Bangalore', 'lat': 12.9716, 'lon': 77.5946, 'areas': [
            {'name': 'MG Road', 'lat': 12.9751, 'lng': 77.6060},
            {'name': 'Indiranagar', 'lat': 12.9784, 'lng': 77.6408},
            {'name': 'Koramangala', 'lat': 12.9352, 'lng': 77.6245},
            {'name': 'HSR Layout', 'lat': 12.9121, 'lng': 77.6446},
            {'name': 'Whitefield', 'lat': 12.9698, 'lng': 77.7499},
            {'name': 'Electronic City', 'lat': 12.8456, 'lng': 77.6603},
            {'name': 'Marathahalli', 'lat': 12.9591, 'lng': 77.7014},
        ]},
        {'city': 'Chennai', 'lat': 13.0827, 'lon': 80.2707, 'areas': [
            {'name': 'Anna Nagar', 'lat': 13.0839, 'lng': 80.2696},
            {'name': 'T Nagar', 'lat': 13.0418, 'lng': 80.2471},
            {'name': 'Mylapore', 'lat': 13.0336, 'lng': 80.2727},
            {'name': 'Nungambakkam', 'lat': 13.0567, 'lng': 80.2523},
            {'name': 'OMR', 'lat': 12.9173, 'lng': 80.2472},
        ]},
        {'city': 'Kolkata', 'lat': 22.5726, 'lon': 88.3639, 'areas': [
            {'name': 'Park Street', 'lat': 22.5524, 'lng': 88.3577},
            {'name': 'Salt Lake', 'lat': 22.5860, 'lng': 88.3966},
            {'name': 'New Town', 'lat': 22.5765, 'lng': 88.4653},
            {'name': 'Bhowanipore', 'lat': 22.5171, 'lng': 88.3519},
        ]},
        {'city': 'Pune', 'lat': 18.5204, 'lon': 73.8567, 'areas': [
            {'name': 'Koregaon Park', 'lat': 18.5362, 'lng': 73.9102},
            {'name': 'Viman Nagar', 'lat': 18.5673, 'lng': 73.9144},
            {'name': 'Shivaji Nagar', 'lat': 18.5312, 'lng': 73.8551},
            {'name': 'Baner', 'lat': 18.5641, 'lng': 73.7790},
            {'name': 'Hinjewadi', 'lat': 18.5908, 'lng': 73.7407},
        ]},
    ]

    charger_types = ['CCS', 'CHAdeMO', 'Type 2', 'Type 1', 'Tesla Supercharger']
    stations = []

    for city_data in cities_data:
        city = city_data['city']
        for area in city_data['areas']:
            num_stations = random.randint(1, 2)
            for i in range(num_stations):
                lat_offset = random.uniform(-0.01, 0.01)
                lon_offset = random.uniform(-0.01, 0.01)

                total_slots = random.randint(2, 10)
                available_slots = random.randint(0, 5)

                # Set color based on availability
                if available_slots == 0:
                    color = 'red'
                elif available_slots == total_slots:
                    color = 'green'
                else:
                    color = 'yellow'

                station = {
                    'id': f"{city.lower()}_{area['name'].lower().replace(' ', '_')}_{i}",
                    'name': f"{area['name']} EV Station",
                    'address': f"{area['name']}, {city}",
                    'latitude': area['lat'] + lat_offset,
                    'longitude': area['lng'] + lon_offset,
                    'total_slots': total_slots,
                    'available_slots': available_slots,
                    'charger_type': random.choice(charger_types),
                    'price_per_hour': round(random.uniform(50, 200), 2),
                    'status': 'active',
                    'color': color
                }
                stations.append(station)

    return stations

@app.route('/api/station/<station_id>', methods=['GET'])
def get_station(station_id):
    # Check if it's a sample or india or tomtom station ID
    if station_id.startswith('sample_') or station_id.startswith('india_') or station_id.startswith('tomtom_'):
        return get_sample_station_by_id(station_id)

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM stations WHERE id = ?", (station_id,))
    station = cursor.fetchone()

    cursor.execute("SELECT * FROM slots WHERE station_id = ?", (station_id,))
    slots = cursor.fetchall()

    conn.close()

    if station:
        slot_list = [{'id': s['id'], 'slot_number': s['slot_number'], 'is_available': s['is_available']} for s in slots]

        return jsonify({
            'id': station['id'],
            'name': station['name'],
            'address': station['address'],
            'latitude': station['latitude'],
            'longitude': station['longitude'],
            'total_slots': station['total_slots'],
            'available_slots': station['available_slots'],
            'charger_type': station['charger_type'],
            'price_per_hour': station['price_per_hour'],
            'status': station['status'],
            'slots': slot_list
        })
    return jsonify({'error': 'Station not found'})

def get_sample_station_by_id(station_id):
    """Get station from sample data or TomTom by ID"""
    import random

    # Check if it's a TomTom station - fetch from API
    if station_id.startswith('tomtom_'):
        tomtom_stations = get_tomtom_hyderabad_stations()
        for s in tomtom_stations:
            if s['id'] == station_id:
                # Generate mock slots
                slots = []
                for i in range(1, s['total_slots'] + 1):
                    slots.append({
                        'id': f"{station_id}_slot_{i}",
                        'slot_number': i,
                        'is_available': 1 if i <= s['available_slots'] else 0
                    })
                return jsonify({
                    'id': s['id'],
                    'name': s['name'],
                    'address': s['address'],
                    'latitude': s['latitude'],
                    'longitude': s['longitude'],
                    'total_slots': s['total_slots'],
                    'available_slots': s['available_slots'],
                    'charger_type': s['charger_type'],
                    'price_per_hour': s['price_per_hour'],
                    'status': 'active',
                    'slots': slots
                })
        return jsonify({'error': 'Station not found'})

    # Get all India stations data (sample data)
    all_stations_data = get_all_india_stations_data()

    for s in all_stations_data:
        if s['id'] == station_id:
            # Generate mock slots
            slots = []
            for i in range(1, s['total_slots'] + 1):
                slots.append({
                    'id': f"{station_id}_slot_{i}",
                    'slot_number': i,
                    'is_available': 1 if i <= s['available_slots'] else 0
                })

            return jsonify({
                'id': s['id'],
                'name': s['name'],
                'address': s['address'],
                'latitude': s['latitude'],
                'longitude': s['longitude'],
                'total_slots': s['total_slots'],
                'available_slots': s['available_slots'],
                'charger_type': s['charger_type'],
                'price_per_hour': s['price_per_hour'],
                'status': 'active',
                'slots': slots
            })

    return jsonify({'error': 'Station not found'})

def get_all_india_stations_data():
    """Get all India stations data (used by helper functions) - 500+ stations across India"""
    import random

    # Major Indian cities with their areas and coordinates (expanded to 30+ cities)
    cities_data = [
        # Hyderabad
        {'city': 'Hyderabad', 'lat': 17.3850, 'lon': 78.4867, 'areas': [
            {'name': 'Hitech City', 'lat': 17.4474, 'lng': 78.3762},
            {'name': 'Cyber Towers', 'lat': 17.4495, 'lng': 78.3745},
            {'name': 'Mindspace', 'lat': 17.4520, 'lng': 78.3680},
            {'name': 'Gachibowli', 'lat': 17.4401, 'lng': 78.3489},
            {'name': 'Banjara Hills', 'lat': 17.4126, 'lng': 78.4482},
            {'name': 'Jubilee Hills', 'lat': 17.4312, 'lng': 78.4084},
            {'name': 'Madhapur', 'lat': 17.4512, 'lng': 78.3918},
            {'name': 'Kukatpally', 'lat': 17.4850, 'lng': 78.4150},
            {'name': 'Secunderabad', 'lat': 17.4329, 'lng': 78.5012},
            {'name': 'Begumpet', 'lat': 17.4375, 'lng': 78.4635},
            {'name': 'KPHB', 'lat': 17.4935, 'lng': 78.4015},
            {'name': 'Miyapur', 'lat': 17.4985, 'lng': 78.3820},
            {'name': 'Ameerpet', 'lat': 17.4135, 'lng': 78.4385},
            {'name': 'Somajiguda', 'lat': 17.4250, 'lng': 78.4520},
            {'name': 'Panjagutta', 'lat': 17.4195, 'lng': 78.4485},
            {'name': 'Lakdi Ka Pul', 'lat': 17.4055, 'lng': 78.4685},
            {'name': 'Shamshabad', 'lat': 17.3185, 'lng': 78.5455},
            {'name': 'Rajendranagar', 'lat': 17.3585, 'lng': 78.3955},
            {'name': 'Attapur', 'lat': 17.3955, 'lng': 78.4425},
            {'name': 'Tarnaka', 'lat': 17.4585, 'lng': 78.5285},
        ]},
        # Mumbai
        {'city': 'Mumbai', 'lat': 19.0760, 'lon': 72.8777, 'areas': [
            {'name': 'Bandra Kurla Complex', 'lat': 19.0590, 'lng': 72.8650},
            {'name': 'Powai', 'lat': 19.1170, 'lng': 72.9100},
            {'name': 'Andheri East', 'lat': 19.1197, 'lng': 72.8468},
            {'name': 'Andheri West', 'lat': 19.1365, 'lng': 72.8299},
            {'name': 'Malad', 'lat': 19.1861, 'lng': 72.8400},
            {'name': 'Juhu', 'lat': 19.0963, 'lng': 72.8275},
            {'name': 'Worli', 'lat': 18.9984, 'lng': 72.8176},
            {'name': 'Lower Parel', 'lat': 18.9966, 'lng': 72.8257},
            {'name': 'Nariman Point', 'lat': 18.9350, 'lng': 72.8275},
            {'name': 'Marine Drive', 'lat': 18.9438, 'lng': 72.8234},
            {'name': 'Goregaon', 'lat': 19.1650, 'lng': 72.8480},
            {'name': 'Kandivali', 'lat': 19.2055, 'lng': 72.8520},
            {'name': 'Borivali', 'lat': 19.2285, 'lng': 72.8565},
            {'name': 'Mira Road', 'lat': 19.2815, 'lng': 72.8675},
            {'name': 'Thane', 'lat': 19.1860, 'lng': 72.9750},
            {'name': 'Navi Mumbai', 'lat': 19.0330, 'lng': 73.0299},
            {'name': 'Vashi', 'lat': 19.0660, 'lng': 73.0150},
            {'name': 'Panvel', 'lat': 18.9915, 'lng': 73.1115},
            {'name': 'Dadar', 'lat': 19.0175, 'lng': 72.8420},
            {'name': 'Kurla', 'lat': 19.0655, 'lng': 72.8785},
        ]},
        # Delhi
        {'city': 'Delhi', 'lat': 28.7041, 'lon': 77.1025, 'areas': [
            {'name': 'Connaught Place', 'lat': 28.6315, 'lng': 77.2197},
            {'name': 'Nehru Place', 'lat': 28.5492, 'lng': 77.2561},
            {'name': 'Saket', 'lat': 28.5244, 'lng': 77.2068},
            {'name': 'Dwarka', 'lat': 28.5921, 'lng': 77.0460},
            {'name': 'Rohini', 'lat': 28.7408, 'lng': 77.0853},
            {'name': 'Janakpuri', 'lat': 28.6215, 'lng': 77.0788},
            {'name': 'Karol Bagh', 'lat': 28.6517, 'lng': 77.1892},
            {'name': 'Lajpat Nagar', 'lat': 28.5667, 'lng': 77.2394},
            {'name': 'Hauz Khas', 'lat': 28.5494, 'lng': 77.2001},
            {'name': 'Aerocity', 'lat': 28.5727, 'lng': 77.1199},
            {'name': 'Vasant Kunj', 'lat': 28.5205, 'lng': 77.1605},
            {'name': 'Rajouri Garden', 'lat': 28.6475, 'lng': 77.1195},
            {'name': 'Paharganj', 'lat': 28.6425, 'lng': 77.2155},
            {'name': 'Chandni Chowk', 'lat': 28.6515, 'lng': 77.2335},
            {'name': 'Pitampura', 'lat': 28.6915, 'lng': 77.1315},
            {'name': ' Shalimar Bagh', 'lat': 28.7095, 'lng': 77.1585},
            {'name': 'Mayur Vihar', 'lat': 28.5635, 'lng': 77.2755},
            {'name': 'Preet Vihar', 'lat': 28.5815, 'lng': 77.2885},
            {'name': ' Laxmi Nagar', 'lat': 28.6315, 'lng': 77.2785},
            {'name': 'Kalkaji', 'lat': 28.5415, 'lng': 77.2455},
        ]},
        # Bangalore
        {'city': 'Bangalore', 'lat': 12.9716, 'lon': 77.5946, 'areas': [
            {'name': 'MG Road', 'lat': 12.9751, 'lng': 77.6060},
            {'name': 'Indiranagar', 'lat': 12.9784, 'lng': 77.6408},
            {'name': 'Koramangala', 'lat': 12.9352, 'lng': 77.6245},
            {'name': 'HSR Layout', 'lat': 12.9121, 'lng': 77.6446},
            {'name': 'Whitefield', 'lat': 12.9698, 'lng': 77.7499},
            {'name': 'Electronic City', 'lat': 12.8456, 'lng': 77.6603},
            {'name': 'Marathahalli', 'lat': 12.9591, 'lng': 77.7014},
            {'name': 'JP Nagar', 'lat': 12.9150, 'lng': 77.5846},
            {'name': 'Jayanagar', 'lat': 12.9250, 'lng': 77.5833},
            {'name': 'Malleswaram', 'lat': 13.0033, 'lng': 77.5960},
            {'name': 'Bannerghatta', 'lat': 12.8925, 'lng': 77.6005},
            {'name': 'Bellandur', 'lat': 12.9255, 'lng': 77.6765},
            {'name': 'Sarjapur', 'lat': 12.9145, 'lng': 77.7825},
            {'name': 'Hebbal', 'lat': 13.0355, 'lng': 77.5975},
            {'name': 'Yeshwanthpur', 'lat': 13.0285, 'lng': 77.5385},
            {'name': 'Peenya', 'lat': 13.0285, 'lng': 77.5635},
            {'name': 'Rajajinagar', 'lat': 12.9985, 'lng': 77.5485},
            {'name': 'Vijayanagar', 'lat': 12.9715, 'lng': 77.5365},
            {'name': 'Banashankari', 'lat': 12.9245, 'lng': 77.5465},
            {'name': 'Uttarahalli', 'lat': 12.9085, 'lng': 77.5285},
        ]},
        # Chennai
        {'city': 'Chennai', 'lat': 13.0827, 'lon': 80.2707, 'areas': [
            {'name': 'Anna Nagar', 'lat': 13.0839, 'lng': 80.2696},
            {'name': 'T Nagar', 'lat': 13.0418, 'lng': 80.2471},
            {'name': 'Mylapore', 'lat': 13.0336, 'lng': 80.2727},
            {'name': 'Nungambakkam', 'lat': 13.0567, 'lng': 80.2523},
            {'name': 'OMR', 'lat': 12.9173, 'lng': 80.2472},
            {'name': 'Thoraipakkam', 'lat': 12.9428, 'lng': 80.2347},
            {'name': 'Tambaram', 'lat': 12.9248, 'lng': 80.1368},
            {'name': 'Guindy', 'lat': 13.0067, 'lng': 80.2123},
            {'name': 'Porur', 'lat': 13.0574, 'lng': 80.1573},
            {'name': 'Poonamallee', 'lat': 13.0466, 'lng': 80.1035},
            {'name': 'Adyar', 'lat': 13.0035, 'lng': 80.2535},
            {'name': 'Besant Nagar', 'lat': 12.9985, 'lng': 80.2685},
            {'name': 'Chromepet', 'lat': 12.9515, 'lng': 80.1465},
            {'name': 'Tirusulam', 'lat': 12.9515, 'lng': 80.1885},
            {'name': 'Sholinganallur', 'lat': 12.9085, 'lng': 80.2285},
            {'name': 'Siruseri', 'lat': 12.8235, 'lng': 80.2285},
            {'name': 'Kandanchavadi', 'lat': 12.9285, 'lng': 80.2585},
            {'name': 'Perungudi', 'lat': 12.9485, 'lng': 80.2485},
            {'name': 'Velachery', 'lat': 12.9785, 'lng': 80.2185},
            {'name': 'Madipakkam', 'lat': 12.9685, 'lng': 80.1985},
        ]},
        # Kolkata
        {'city': 'Kolkata', 'lat': 22.5726, 'lon': 88.3639, 'areas': [
            {'name': 'Park Street', 'lat': 22.5524, 'lng': 88.3577},
            {'name': 'Salt Lake', 'lat': 22.5860, 'lng': 88.3966},
            {'name': 'New Town', 'lat': 22.5765, 'lng': 88.4653},
            {'name': 'Bhowanipore', 'lat': 22.5171, 'lng': 88.3519},
            {'name': 'Gariahat', 'lat': 22.5123, 'lng': 88.3626},
            {'name': 'Ruby', 'lat': 22.5076, 'lng': 88.3698},
            {'name': 'Rajarhat', 'lat': 22.5890, 'lng': 88.4495},
            {'name': 'Baguiati', 'lat': 22.5950, 'lng': 88.4271},
            {'name': 'Howrah', 'lat': 22.5958, 'lng': 88.2937},
            {'name': 'Behala', 'lat': 22.5091, 'lng': 88.3103},
            {'name': 'Ballygunge', 'lat': 22.5185, 'lng': 88.3515},
            {'name': 'Alipore', 'lat': 22.5365, 'lng': 88.3315},
            {'name': 'Tollygunge', 'lat': 22.4715, 'lng': 88.3415},
            {'name': 'Jadavpur', 'lat': 22.4985, 'lng': 88.3715},
            {'name': 'Baranagar', 'lat': 22.6415, 'lng': 88.3715},
            {'name': 'Dum Dum', 'lat': 22.6215, 'lng': 88.4015},
            {'name': 'Belgharia', 'lat': 22.6585, 'lng': 88.3715},
            {'name': 'Khardaha', 'lat': 22.7215, 'lng': 88.3715},
            {'name': 'Bidhannagar', 'lat': 22.5815, 'lng': 88.4215},
            {'name': 'Salt Lake Sector V', 'lat': 22.5715, 'lng': 88.4315},
        ]},
        # Pune
        {'city': 'Pune', 'lat': 18.5204, 'lon': 73.8567, 'areas': [
            {'name': 'Koregaon Park', 'lat': 18.5362, 'lng': 73.9105},
            {'name': 'Shivaji Nagar', 'lat': 18.5312, 'lng': 73.8682},
            {'name': 'Viman Nagar', 'lat': 18.5682, 'lng': 73.9191},
            {'name': 'Aundh', 'lat': 18.5642, 'lng': 73.8070},
            {'name': 'Baner', 'lat': 18.5714, 'lng': 73.7935},
            {'name': 'Hinjewadi', 'lat': 18.5997, 'lng': 73.7383},
            {'name': 'Wakad', 'lat': 18.5996, 'lng': 73.7653},
            {'name': 'Pimple Saudagar', 'lat': 18.5985, 'lng': 73.7879},
            {'name': 'Khadki', 'lat': 18.5647, 'lng': 73.9657},
            {'name': 'Yerwada', 'lat': 18.5498, 'lng': 73.8893},
            {'name': 'Kharadi', 'lat': 18.5385, 'lng': 73.9485},
            {'name': 'Mundhwa', 'lat': 18.5215, 'lng': 73.9385},
            {'name': 'Wagholi', 'lat': 18.5785, 'lng': 73.9585},
            {'name': 'Lohegaon', 'lat': 18.4885, 'lng': 73.9185},
            {'name': 'Dhanori', 'lat': 18.4985, 'lng': 73.8785},
            {'name': 'Vadgaon Sheri', 'lat': 18.5485, 'lng': 73.9285},
            {'name': 'Wadgaon Bk', 'lat': 18.5685, 'lng': 73.9085},
            {'name': 'Pune Station', 'lat': 18.5285, 'lng': 73.8785},
            {'name': 'Shivajinagar', 'lat': 18.5312, 'lng': 73.8682},
            {'name': 'Deccan', 'lat': 18.5185, 'lng': 73.8485},
        ]},
        # Ahmedabad
        {'city': 'Ahmedabad', 'lat': 23.0225, 'lon': 72.5714, 'areas': [
            {'name': 'SG Highway', 'lat': 23.0254, 'lng': 72.5063},
            {'name': 'Prahlad Nagar', 'lat': 23.0143, 'lng': 72.5176},
            {'name': 'Bodakdev', 'lat': 23.0421, 'lng': 72.5289},
            {'name': 'Vastrapur', 'lat': 23.0365, 'lng': 72.5157},
            {'name': 'Thaltej', 'lat': 23.0523, 'lng': 72.5034},
            {'name': 'Navrangpura', 'lat': 23.0335, 'lng': 72.5578},
            {'name': 'Satellite', 'lat': 23.0282, 'lng': 72.5115},
            {'name': 'Science City', 'lat': 23.0769, 'lng': 72.5026},
            {'name': 'Maninagar', 'lat': 23.0736, 'lng': 72.5887},
            {'name': 'Airport', 'lat': 23.0738, 'lng': 72.6345},
            {'name': 'Paldi', 'lat': 22.9915, 'lng': 72.5585},
            {'name': 'Ellisbridge', 'lat': 23.0215, 'lng': 72.5485},
            {'name': 'CG Road', 'lat': 23.0285, 'lng': 72.5685},
            {'name': 'Law Garden', 'lat': 23.0385, 'lng': 72.5785},
            {'name': 'Kalupur', 'lat': 23.0585, 'lng': 72.5785},
            {'name': 'Naroda', 'lat': 23.0785, 'lng': 72.6585},
            {'name': 'Bapunagar', 'lat': 23.0485, 'lng': 72.6285},
            {'name': 'Nikol', 'lat': 22.9985, 'lng': 72.6585},
            {'name': 'CTM', 'lat': 22.9985, 'lng': 72.5885},
            {'name': 'Isanpur', 'lat': 22.9685, 'lng': 72.6585},
        ]},
        # Jaipur
        {'city': 'Jaipur', 'lat': 26.9124, 'lon': 75.7873, 'areas': [
            {'name': 'MI Road', 'lat': 26.9196, 'lng': 75.7878},
            {'name': 'C Scheme', 'lat': 26.8949, 'lng': 75.7923},
            {'name': 'Vaishali Nagar', 'lat': 26.8877, 'lng': 75.7217},
            {'name': 'Malviya Nagar', 'lat': 26.8537, 'lng': 75.8266},
            {'name': 'JLN Marg', 'lat': 26.8715, 'lng': 75.7755},
            {'name': 'Sanganer', 'lat': 26.8125, 'lng': 75.7868},
            {'name': 'Raja Park', 'lat': 26.8923, 'lng': 75.8027},
            {'name': 'Mansarovar', 'lat': 26.8367, 'lng': 75.7648},
            {'name': 'Pratap Nagar', 'lat': 26.8389, 'lng': 75.8314},
            {'name': 'Airport', 'lat': 26.8242, 'lng': 75.8064},
            {'name': 'Bani Park', 'lat': 26.9385, 'lng': 75.7785},
            {'name': 'Sitapura', 'lat': 26.8285, 'lng': 75.8285},
            {'name': 'Jagatpura', 'lat': 26.8485, 'lng': 75.8585},
            {'name': 'Tonk Road', 'lat': 26.8785, 'lng': 75.8185},
            {'name': 'Durgapura', 'lat': 26.8785, 'lng': 75.7685},
            {'name': 'Swej Farm', 'lat': 26.8585, 'lng': 75.7385},
            {'name': 'Jhotwara', 'lat': 26.9685, 'lng': 75.7685},
            {'name': 'Khatipura', 'lat': 26.9585, 'lng': 75.7185},
            {'name': 'Kotputali', 'lat': 27.1285, 'lng': 75.5585},
            {'name': 'Amer', 'lat': 26.9785, 'lng': 75.8485},
        ]},
        # Surat
        {'city': 'Surat', 'lat': 21.1702, 'lon': 72.8311, 'areas': [
            {'name': 'Adajan', 'lat': 21.1645, 'lng': 72.7659},
            {'name': 'Katargam', 'lat': 21.2403, 'lng': 72.8630},
            {'name': 'Varachha', 'lat': 21.2387, 'lng': 72.8543},
            {'name': 'Nanpura', 'lat': 21.1898, 'lng': 72.8280},
            {'name': 'Ghod Dod Road', 'lat': 21.1761, 'lng': 72.8420},
            {'name': 'Athwa Lines', 'lat': 21.1893, 'lng': 72.8208},
            {'name': 'Piplod', 'lat': 21.1413, 'lng': 72.7896},
            {'name': 'Udhna', 'lat': 21.1918, 'lng': 72.8528},
            {'name': 'Bamroli', 'lat': 21.2093, 'lng': 72.7760},
            {'name': 'Airport', 'lat': 21.1144, 'lng': 72.7420},
            {'name': 'Dindoli', 'lat': 21.2285, 'lng': 72.8585},
            {'name': 'Umerpada', 'lat': 21.2185, 'lng': 72.8685},
            {'name': 'Puna Kumbharia', 'lat': 21.2085, 'lng': 72.7885},
            {'name': 'Kamrej', 'lat': 21.3285, 'lng': 72.8585},
            {'name': 'Bhestan', 'lat': 21.1685, 'lng': 72.7885},
            {'name': 'Jiygaon', 'lat': 21.1885, 'lng': 72.7685},
            {'name': 'Nana Varachha', 'lat': 21.2585, 'lng': 72.8685},
            {'name': 'Mota Varachha', 'lat': 21.2485, 'lng': 72.8785},
            {'name': 'Sarthana', 'lat': 21.2785, 'lng': 72.9185},
            {'name': 'Dumas', 'lat': 21.0785, 'lng': 72.6985},
        ]},
        # Lucknow
        {'city': 'Lucknow', 'lat': 26.8467, 'lon': 80.9462, 'areas': [
            {'name': 'Hazratganj', 'lat': 26.8467, 'lng': 80.9462},
            {'name': 'Gomti Nagar', 'lat': 26.8265, 'lng': 80.9885},
            {'name': 'Indiranagar', 'lat': 26.8785, 'lng': 80.9285},
            {'name': 'Alambagh', 'lat': 26.7985, 'lng': 80.9285},
            {'name': 'Aminabad', 'lat': 26.8385, 'lng': 80.9185},
            {'name': 'Charbagh', 'lat': 26.8185, 'lng': 80.9085},
            {'name': 'Chowk', 'lat': 26.8585, 'lng': 80.9385},
            {'name': 'Mohanlalganj', 'lat': 26.7885, 'lng': 80.9785},
            {'name': 'Tal Katora', 'lat': 26.8615, 'lng': 80.9515},
            {'name': 'Kaiserbagh', 'lat': 26.8315, 'lng': 80.9185},
            {'name': 'Mahanagar', 'lat': 26.8715, 'lng': 80.9715},
            {'name': 'Rajajipuram', 'lat': 26.8815, 'lng': 80.8915},
            {'name': 'Vikas Nagar', 'lat': 26.8615, 'lng': 80.9185},
            {'name': 'Kalyanpur', 'lat': 26.9315, 'lng': 80.9315},
            {'name': 'Jankipuram', 'lat': 26.9115, 'lng': 80.9415},
            {'name': 'Sarojini Nagar', 'lat': 26.8915, 'lng': 80.9515},
            {'name': 'Priyadarshani', 'lat': 26.8515, 'lng': 80.9615},
            {'name': 'Ganganagar', 'lat': 26.8615, 'lng': 80.9815},
            {'name': 'Bhootnath', 'lat': 26.8715, 'lng': 80.9915},
            {'name': 'Eldeco', 'lat': 26.8415, 'lng': 80.9715},
        ]},
        # Chandigarh
        {'city': 'Chandigarh', 'lat': 30.7333, 'lon': 76.7794, 'areas': [
            {'name': 'Sector 17', 'lat': 30.7333, 'lng': 76.7794},
            {'name': 'Sector 22', 'lat': 30.7285, 'lng': 76.7885},
            {'name': 'Sector 35', 'lat': 30.7485, 'lng': 76.7785},
            {'name': 'Sector 43', 'lat': 30.7385, 'lng': 76.7585},
            {'name': 'Sector 9', 'lat': 30.7185, 'lng': 76.7985},
            {'name': 'Sector 8', 'lat': 30.7135, 'lng': 76.7885},
            {'name': 'Sector 34', 'lat': 30.7435, 'lng': 76.7685},
            {'name': 'Sector 26', 'lat': 30.7535, 'lng': 76.7885},
            {'name': 'Sector 15', 'lat': 30.7285, 'lng': 76.7585},
            {'name': 'Sector 18', 'lat': 30.7335, 'lng': 76.7685},
            {'name': 'Sector 43 Market', 'lat': 30.7385, 'lng': 76.7535},
            {'name': 'Sector 37', 'lat': 30.7585, 'lng': 76.7685},
            {'name': 'Sector 44', 'lat': 30.7285, 'lng': 76.7485},
            {'name': 'Sector 52', 'lat': 30.7685, 'lng': 76.7685},
            {'name': 'Sector 63', 'lat': 30.6985, 'lng': 76.7585},
            {'name': 'Manimajra', 'lat': 30.7185, 'lng': 76.8285},
            {'name': 'IT Park', 'lat': 30.7385, 'lng': 76.7985},
            {'name': 'Panchkula', 'lat': 30.6915, 'lng': 76.8545},
            {'name': 'Mohali', 'lat': 30.7285, 'lng': 76.7285},
            {'name': 'Zirakpur', 'lat': 30.6515, 'lng': 76.7515},
        ]},
        # Goa
        {'city': 'Goa', 'lat': 15.2993, 'lon': 74.1240, 'areas': [
            {'name': 'Panaji', 'lat': 15.2993, 'lng': 74.1240},
            {'name': 'Margao', 'lat': 15.2615, 'lng': 73.9615},
            {'name': 'Vasco da Gama', 'lat': 15.3885, 'lng': 73.8585},
            {'name': 'Panjim', 'lat': 15.3085, 'lng': 73.9185},
            {'name': 'Benaulim', 'lat': 15.2785, 'lng': 73.9185},
            {'name': 'Cansaulim', 'lat': 15.3185, 'lng': 73.9385},
            {'name': 'Dona Paula', 'lat': 15.4585, 'lng': 73.9185},
            {'name': 'Carambolim', 'lat': 15.4785, 'lng': 73.9585},
            {'name': 'Mapusa', 'lat': 15.5985, 'lng': 73.8085},
            {'name': 'Calangute', 'lat': 15.5485, 'lng': 73.7585},
            {'name': 'Baga', 'lat': 15.5685, 'lng': 73.7485},
            {'name': 'Anjuna', 'lat': 15.5785, 'lng': 73.7385},
            {'name': 'Vagator', 'lat': 15.5985, 'lng': 73.7385},
            {'name': 'Morjim', 'lat': 15.6285, 'lng': 73.7285},
            {'name': 'Arambol', 'lat': 15.6785, 'lng': 73.7085},
            {'name': 'Pernem', 'lat': 15.7185, 'lng': 73.7585},
            {'name': 'Colva', 'lat': 15.2785, 'lng': 73.9285},
            {'name': 'Betalbatim', 'lat': 15.2885, 'lng': 73.9485},
            {'name': 'Cavelossim', 'lat': 15.2685, 'lng': 73.9185},
            {'name': 'Mobor', 'lat': 15.2585, 'lng': 73.8985},
        ]},
        # Kochi
        {'city': 'Kochi', 'lat': 9.9312, 'lon': 76.2673, 'areas': [
            {'name': 'MG Road', 'lat': 9.9312, 'lng': 76.2673},
            {'name': 'Marine Drive', 'lat': 9.9515, 'lng': 76.2585},
            {'name': 'Kochi Metro', 'lat': 9.9685, 'lng': 76.2885},
            {'name': 'Vytilla', 'lat': 9.9585, 'lng': 76.3185},
            {'name': 'Edappally', 'lat': 9.9285, 'lng': 76.3185},
            {'name': 'Palarivattom', 'lat': 9.9385, 'lng': 76.2985},
            {'name': 'Kaloor', 'lat': 9.9785, 'lng': 76.2985},
            {'name': 'Tripunithura', 'lat': 9.9185, 'lng': 76.3385},
            {'name': 'Ernakulam', 'lat': 9.9415, 'lng': 76.2715},
            {'name': 'Fort Kochi', 'lat': 9.9615, 'lng': 76.2385},
            {'name': 'Willingdon Island', 'lat': 9.9815, 'lng': 76.2615},
            {'name': 'Kadavanthra', 'lat': 9.9615, 'lng': 76.3115},
            {'name': 'Elamkulam', 'lat': 9.9315, 'lng': 76.3215},
            {'name': 'Vyttila', 'lat': 9.9585, 'lng': 76.3285},
            {'name': 'Ponnurunni', 'lat': 9.9885, 'lng': 76.3185},
            {'name': 'Kadungalloor', 'lat': 9.9085, 'lng': 76.3185},
            {'name': 'Aluva', 'lat': 9.8785, 'lng': 76.3485},
            {'name': 'Angamaly', 'lat': 10.1685, 'lng': 76.3585},
            {'name': 'Perumbavoor', 'lat': 10.0285, 'lng': 76.3985},
            {'name': 'Muvattupuzha', 'lat': 9.9785, 'lng': 76.5785},
        ]},
        # Vizag
        {'city': 'Visakhapatnam', 'lat': 17.6868, 'lon': 83.2185, 'areas': [
            {'name': 'MVP Colony', 'lat': 17.6868, 'lng': 83.2185},
            {'name': 'Dwaraka Nagar', 'lat': 17.7515, 'lng': 83.2185},
            {'name': 'Madhurawada', 'lat': 17.8215, 'lng': 83.2785},
            {'name': 'Gajuwaka', 'lat': 17.6815, 'lng': 83.1585},
            {'name': 'Pendurthi', 'lat': 17.8715, 'lng': 83.2685},
            {'name': 'Anakapalle', 'lat': 17.6915, 'lng': 83.0015},
            {'name': 'Kurmannapalem', 'lat': 17.5815, 'lng': 83.2185},
            {'name': 'Kommadi', 'lat': 17.8215, 'lng': 83.3385},
            {'name': 'Maddilapalem', 'lat': 17.7415, 'lng': 83.2885},
            {'name': 'Siripuram', 'lat': 17.7265, 'lng': 83.3015},
            {'name': 'Ram Nagar', 'lat': 17.7165, 'lng': 83.2915},
            {'name': 'Seethammadhara', 'lat': 17.7365, 'lng': 83.2215},
            {'name': 'Paanduranga', 'lat': 17.7265, 'lng': 83.2115},
            {'name': 'Chinna Waltair', 'lat': 17.7065, 'lng': 83.2915},
            {'name': 'Lawson Bay', 'lat': 17.7365, 'lng': 83.3415},
            {'name': 'Akkayyapalem', 'lat': 17.7665, 'lng': 83.2315},
            {'name': 'Kailash Nagar', 'lat': 17.7565, 'lng': 83.2415},
            {'name': 'Pothinamallayya', 'lat': 17.7415, 'lng': 83.2515},
            {'name': 'Yendada', 'lat': 17.7715, 'lng': 83.3215},
            {'name': 'Rushikonda', 'lat': 17.7915, 'lng': 83.3615},
        ]},
        # Bhubaneswar
        {'city': 'Bhubaneswar', 'lat': 20.2961, 'lon': 85.8245, 'areas': [
            {'name': 'Bhubaneswar Railway', 'lat': 20.2961, 'lng': 85.8245},
            {'name': 'Unit 1', 'lat': 20.2715, 'lng': 85.8185},
            {'name': 'Unit 3', 'lat': 20.2615, 'lng': 85.8285},
            {'name': 'Kharabela Nagar', 'lat': 20.2815, 'lng': 85.8385},
            {'name': 'Satya Nagar', 'lat': 20.2915, 'lng': 85.8585},
            {'name': 'Jaydev Vihar', 'lat': 20.3015, 'lng': 85.8685},
            {'name': 'Nayapalli', 'lat': 20.3115, 'lng': 85.7985},
            {'name': 'Sahid Nagar', 'lat': 20.2915, 'lng': 85.7885},
            {'name': 'Acharya Vihar', 'lat': 20.3215, 'lng': 85.8185},
            {'name': 'Sasana', 'lat': 20.3315, 'lng': 85.8285},
            {'name': 'Baramunda', 'lat': 20.3415, 'lng': 85.8785},
            {'name': 'Jharpada', 'lat': 20.3515, 'lng': 85.8685},
            {'name': 'Patia', 'lat': 20.3615, 'lng': 85.7885},
            {'name': 'Chandrasekharpur', 'lat': 20.3515, 'lng': 85.7585},
            {'name': 'Nilakantha', 'lat': 20.2715, 'lng': 85.8485},
            {'name': 'Rajbati', 'lat': 20.2515, 'lng': 85.8085},
            {'name': 'Gajapati Nagar', 'lat': 20.2415, 'lng': 85.8185},
            {'name': 'Bomikhal', 'lat': 20.2315, 'lng': 85.8285},
            {'name': 'Rasalgarh', 'lat': 20.2615, 'lng': 85.8685},
            {'name': 'Kalinga Nagar', 'lat': 20.2815, 'lng': 85.8785},
        ]},
        # Coimbatore
        {'city': 'Coimbatore', 'lat': 11.0168, 'lon': 76.9558, 'areas': [
            {'name': 'RS Puram', 'lat': 11.0168, 'lng': 76.9558},
            {'name': 'Gandhipuram', 'lat': 11.0285, 'lng': 76.9685},
            {'name': 'Peelamedu', 'lat': 11.0385, 'lng': 76.9785},
            {'name': 'Singanallur', 'lat': 11.0185, 'lng': 77.0085},
            {'name': 'Kalapatti', 'lat': 11.0485, 'lng': 77.0185},
            {'name': 'Sivananda Colony', 'lat': 11.0585, 'lng': 76.9585},
            {'name': 'Tatabad', 'lat': 11.0385, 'lng': 76.9485},
            {'name': 'Pappanaickenpalayam', 'lat': 11.0785, 'lng': 76.9485},
            {'name': 'Vadavalli', 'lat': 11.0685, 'lng': 76.9285},
            {'name': 'Thudiyalur', 'lat': 11.0885, 'lng': 76.9385},
            {'name': 'Saravanampatti', 'lat': 11.0885, 'lng': 76.9885},
            {'name': 'Ganapathy', 'lat': 11.0485, 'lng': 76.9985},
            {'name': 'Koundampalayam', 'lat': 11.0585, 'lng': 77.0285},
            {'name': 'Kuniyamuthur', 'lat': 10.9985, 'lng': 76.9685},
            {'name': 'Ondipudur', 'lat': 10.9885, 'lng': 76.9785},
            {'name': 'Podanur', 'lat': 10.9785, 'lng': 76.9585},
            {'name': 'Madukkarai', 'lat': 10.9585, 'lng': 76.9785},
            {'name': 'Malumichampatti', 'lat': 10.9685, 'lng': 77.0185},
            {'name': 'Karamadai', 'lat': 11.2485, 'lng': 76.9585},
            {'name': 'Mettupalayam', 'lat': 11.2985, 'lng': 76.9485},
        ]},
        # Indore
        {'city': 'Indore', 'lat': 22.7196, 'lon': 75.8577, 'areas': [
            {'name': 'MG Road', 'lat': 22.7196, 'lng': 75.8577},
            {'name': 'Rajwada', 'lat': 22.7315, 'lng': 75.8485},
            {'name': 'Sapna Sangeeta', 'lat': 22.7215, 'lng': 75.8685},
            {'name': 'Vijay Nagar', 'lat': 22.7515, 'lng': 75.8885},
            {'name': 'AB Road', 'lat': 22.7415, 'lng': 75.8985},
            {'name': 'Khajrana', 'lat': 22.7715, 'lng': 75.8385},
            {'name': 'Bengali Square', 'lat': 22.7815, 'lng': 75.8485},
            {'name': 'LIG Square', 'lat': 22.7115, 'lng': 75.8785},
            {'name': 'Palasia', 'lat': 22.7315, 'lng': 75.8785},
            {'name': 'Race Course', 'lat': 22.7215, 'lng': 75.8385},
            {'name': 'New Palasia', 'lat': 22.7385, 'lng': 75.8785},
            {'name': 'Chhoti Gwaltoli', 'lat': 22.7085, 'lng': 75.8585},
            {'name': 'RNT Marg', 'lat': 22.6985, 'lng': 75.8685},
            {'name': 'Murugappa', 'lat': 22.6885, 'lng': 75.8785},
            {'name': 'Sarafa', 'lat': 22.7015, 'lng': 75.8515},
            {'name': 'Sati Kunj', 'lat': 22.6915, 'lng': 75.8615},
            {'name': 'GPO', 'lat': 22.7115, 'lng': 75.8615},
            {'name': 'Mhow', 'lat': 22.5015, 'lng': 75.7615},
            {'name': 'Dewas', 'lat': 22.9615, 'lng': 76.0515},
            {'name': 'Ujjain', 'lat': 23.1815, 'lng': 75.7685},
        ]},
        # Nagpur
        {'city': 'Nagpur', 'lat': 21.1458, 'lon': 79.0882, 'areas': [
            {'name': 'Sitabuldi', 'lat': 21.1458, 'lng': 79.0882},
            {'name': 'Mahal', 'lat': 21.1315, 'lng': 79.0985},
            {'name': 'Dharampeth', 'lat': 21.1415, 'lng': 79.0685},
            {'name': 'Sakkardara', 'lat': 21.1615, 'lng': 79.0785},
            {'name': 'Lakadganj', 'lat': 21.1515, 'lng': 79.0585},
            {'name': 'Gandhibagh', 'lat': 21.1715, 'lng': 79.0885},
            {'name': 'Mankunrd', 'lat': 21.1315, 'lng': 79.1185},
            {'name': 'Pratap Nagar', 'lat': 21.1215, 'lng': 79.0785},
            {'name': 'Shivaji Nagar', 'lat': 21.1515, 'lng': 79.1285},
            {'name': 'Bajaj Nagar', 'lat': 21.1385, 'lng': 79.0655},
            {'name': 'Pande Layout', 'lat': 21.1715, 'lng': 79.0685},
            {'name': 'Ramdaspeth', 'lat': 21.1415, 'lng': 79.0515},
            {'name': 'Kamptee', 'lat': 21.2215, 'lng': 79.1985},
            {'name': 'Wardha Road', 'lat': 21.1115, 'lng': 79.0515},
            {'name': 'Hingna', 'lat': 21.0915, 'lng': 79.0515},
            {'name': 'Kamptee Road', 'lat': 21.1815, 'lng': 79.1585},
            {'name': 'Amravati Road', 'lat': 21.1915, 'lng': 79.0785},
            {'name': 'Katol Road', 'lat': 21.1015, 'lng': 79.1285},
            {'name': 'Koradi Road', 'lat': 21.0615, 'lng': 79.0185},
            {'name': 'Saoner', 'lat': 21.2915, 'lng': 78.9785},
        ]},
        # Patna
        {'city': 'Patna', 'lat': 25.5941, 'lon': 85.1376, 'areas': [
            {'name': 'Boring Road', 'lat': 25.5941, 'lng': 85.1376},
            {'name': 'Kankarbagh', 'lat': 25.6115, 'lng': 85.1485},
            {'name': 'Patna Junction', 'lat': 25.5915, 'lng': 85.1585},
            {'name': 'Frazer Road', 'lat': 25.6015, 'lng': 85.1285},
            {'name': ' Bailey Road', 'lat': 25.6215, 'lng': 85.1185},
            {'name': 'Rajendra Nagar', 'lat': 25.6415, 'lng': 85.1685},
            {'name': 'Masaurhi', 'lat': 25.3515, 'lng': 85.0385},
            {'name': 'Phulwari', 'lat': 25.6515, 'lng': 85.0485},
            {'name': 'Danapur', 'lat': 25.6215, 'lng': 85.0385},
            {'name': 'Khagaul', 'lat': 25.5815, 'lng': 85.0285},
            {'name': 'Gardanibagh', 'lat': 25.5815, 'lng': 85.1685},
            {'name': 'Sadikpur', 'lat': 25.5715, 'lng': 85.1785},
            {'name': 'Dak Bungalow', 'lat': 25.5615, 'lng': 85.1885},
            {'name': 'Gulzarbagh', 'lat': 25.5715, 'lng': 85.0585},
            {'name': 'NIT', 'lat': 25.5915, 'lng': 85.0685},
            {'name': 'Puna', 'lat': 25.5515, 'lng': 85.1285},
            {'name': 'Jaganpura', 'lat': 25.5315, 'lng': 85.1185},
            {'name': 'Saguna', 'lat': 25.5415, 'lng': 85.0985},
            {'name': 'Barh', 'lat': 25.4815, 'lng': 85.4285},
            {'name': 'Hajipur', 'lat': 25.6815, 'lng': 85.2185},
        ]},
        # Ranchi
        {'city': 'Ranchi', 'lat': 23.3441, 'lon': 85.3095, 'areas': [
            {'name': 'Hinoo', 'lat': 23.3441, 'lng': 85.3095},
            {'name': 'Main Road', 'lat': 23.3615, 'lng': 85.3185},
            {'name': 'Birla Chowk', 'lat': 23.3515, 'lng': 85.3285},
            {'name': 'Lake Road', 'lat': 23.3715, 'lng': 85.3385},
            {'name': 'Kanke', 'lat': 23.4415, 'lng': 85.3185},
            {'name': 'Ratu', 'lat': 23.3915, 'lng': 85.2785},
            {'name': 'Itki Road', 'lat': 23.4015, 'lng': 85.2585},
            {'name': 'Argora', 'lat': 23.3215, 'lng': 85.3485},
            {'name': 'Piska More', 'lat': 23.3315, 'lng': 85.3785},
            {'name': 'Namkum', 'lat': 23.3615, 'lng': 85.2485},
            {'name': 'Tupudana', 'lat': 23.2915, 'lng': 85.2985},
            {'name': 'Hatia', 'lat': 23.3015, 'lng': 85.2485},
            {'name': 'Doranda', 'lat': 23.3815, 'lng': 85.2885},
            {'name': 'Jaitpur', 'lat': 23.3615, 'lng': 85.3785},
            {'name': 'Chutia', 'lat': 23.3815, 'lng': 85.3685},
            {'name': 'Bariatu', 'lat': 23.3915, 'lng': 85.3585},
            {'name': 'Boreya', 'lat': 23.3515, 'lng': 85.3985},
            {'name': 'Mandir', 'lat': 23.3415, 'lng': 85.2885},
            {'name': 'Booty', 'lat': 23.3715, 'lng': 85.2485},
            {'name': 'Kadru', 'lat': 23.3515, 'lng': 85.2185},
        ]},
        # Dehradun
        {'city': 'Dehradun', 'lat': 30.3165, 'lon': 78.0322, 'areas': [
            {'name': 'Clock Tower', 'lat': 30.3165, 'lng': 78.0322},
            {'name': 'Rajpur Road', 'lat': 30.3515, 'lng': 78.0185},
            {'name': 'ISBT', 'lat': 30.3315, 'lng': 78.0485},
            {'name': 'Clement Town', 'lat': 30.2615, 'lng': 78.0585},
            {'name': 'Vasant Vihar', 'lat': 30.3415, 'lng': 78.0785},
            {'name': 'Prem Nagar', 'lat': 30.3215, 'lng': 78.0685},
            {'name': 'Kashmir Gate', 'lat': 30.3015, 'lng': 78.0585},
            {'name': 'Malsi', 'lat': 30.3715, 'lng': 78.0985},
            {'name': 'Mussoorie Road', 'lat': 30.3815, 'lng': 78.1085},
            {'name': 'Saharanpur Road', 'lat': 30.3615, 'lng': 77.9985},
            {'name': 'Harrawala', 'lat': 30.3615, 'lng': 78.0285},
            {'name': 'Rishikesh Road', 'lat': 30.3315, 'lng': 78.1185},
            {'name': 'Kulhan', 'lat': 30.2915, 'lng': 78.0285},
            {'name': 'Bhimawala', 'lat': 30.3115, 'lng': 78.0985},
            {'name': 'Garhi Cantt', 'lat': 30.2815, 'lng': 78.0485},
            {'name': 'Dharampur', 'lat': 30.4015, 'lng': 78.1185},
            {'name': 'Herbertpur', 'lat': 30.4315, 'lng': 78.1385},
            {'name': 'Kalsi', 'lat': 30.5115, 'lng': 77.8585},
            {'name': 'Chakrata', 'lat': 30.7115, 'lng': 77.8585},
            {'name': 'Mussoorie', 'lat': 30.4585, 'lng': 78.0685},
        ]},
        # Vadodara
        {'city': 'Vadodara', 'lat': 22.3072, 'lon': 73.1812, 'areas': [
            {'name': 'Alkapuri', 'lat': 22.3072, 'lng': 73.1812},
            {'name': 'Fatehgunj', 'lat': 22.3215, 'lng': 73.1985},
            {'name': 'Sayajigunj', 'lat': 22.3115, 'lng': 73.2085},
            {'name': 'Akota', 'lat': 22.2915, 'lng': 73.1585},
            {'name': 'Gotri', 'lat': 22.3315, 'lng': 73.1685},
            {'name': 'Manjalpur', 'lat': 22.2715, 'lng': 73.1785},
            {'name': 'Waghodia Road', 'lat': 22.3515, 'lng': 73.2185},
            {'name': 'Harni', 'lat': 22.3615, 'lng': 73.2385},
            {'name': 'Ellora Park', 'lat': 22.3415, 'lng': 73.1885},
            {'name': 'Subhanpura', 'lat': 22.3215, 'lng': 73.1685},
            {'name': 'Pratapnagar', 'lat': 22.2815, 'lng': 73.2085},
            {'name': 'Nizampura', 'lat': 22.3315, 'lng': 73.2185},
            {'name': 'Sama', 'lat': 22.3615, 'lng': 73.1785},
            {'name': 'Makarpura', 'lat': 22.2715, 'lng': 73.2385},
            {'name': 'Tandalja', 'lat': 22.2515, 'lng': 73.2185},
            {'name': 'Tarsali', 'lat': 22.2615, 'lng': 73.1985},
            {'name': 'Taj Mahal', 'lat': 22.3015, 'lng': 73.1585},
            {'name': 'Vasna', 'lat': 22.2815, 'lng': 73.1485},
            {'name': 'Karelibaug', 'lat': 22.2915, 'lng': 73.2185},
            {'name': 'Tulsi Nagar', 'lat': 22.3415, 'lng': 73.1585},
        ]},
        # Bhopal
        {'city': 'Bhopal', 'lat': 23.2599, 'lon': 77.4126, 'areas': [
            {'name': 'MP Nagar', 'lat': 23.2599, 'lng': 77.4126},
            {'name': 'BHEL', 'lat': 23.2315, 'lng': 77.4285},
            {'name': 'Shivaji Nagar', 'lat': 23.2415, 'lng': 77.4385},
            {'name': 'Bhopal Junction', 'lat': 23.2915, 'lng': 77.4085},
            {'name': 'Habibganj', 'lat': 23.2315, 'lng': 77.4685},
            {'name': 'Arera Colony', 'lat': 23.2615, 'lng': 77.4585},
            {'name': 'Chuna Bhatti', 'lat': 23.2715, 'lng': 77.4485},
            {'name': 'Saket', 'lat': 23.2515, 'lng': 77.4785},
            {'name': 'TT Nagar', 'lat': 23.2815, 'lng': 77.4185},
            {'name': 'Minal', 'lat': 23.2215, 'lng': 77.5185},
            {'name': 'Bawadia Kalan', 'lat': 23.2115, 'lng': 77.4685},
            {'name': 'Kolar Road', 'lat': 23.2015, 'lng': 77.4785},
            {'name': 'Awadhpura', 'lat': 23.2715, 'lng': 77.3785},
            {'name': 'Berasia', 'lat': 23.4315, 'lng': 77.4185},
            {'name': 'Hoshangabad Road', 'lat': 23.2515, 'lng': 77.5285},
            {'name': 'Chhola Road', 'lat': 23.3115, 'lng': 77.4785},
            {'name': 'Jahangirabad', 'lat': 23.2915, 'lng': 77.4485},
            {'name': 'Ayodhya Nagar', 'lat': 23.3015, 'lng': 77.4685},
            {'name': 'J挂牌 Nagar', 'lat': 23.3115, 'lng': 77.4585},
            {'name': 'Shahpura', 'lat': 23.3315, 'lng': 77.4385},
        ]},
        # Trivandrum
        {'city': 'Thiruvananthapuram', 'lat': 8.5241, 'lon': 76.9366, 'areas': [
            {'name': 'MG Road', 'lat': 8.5241, 'lng': 76.9366},
            {'name': 'Kowdiar', 'lat': 8.5315, 'lng': 76.9285},
            {'name': 'Statue', 'lat': 8.5215, 'lng': 76.9185},
            {'name': 'Palayam', 'lat': 8.5115, 'lng': 76.9285},
            {'name': 'Thampanoor', 'lat': 8.5015, 'lng': 76.9485},
            {'name': 'Karamana', 'lat': 8.4815, 'lng': 76.9185},
            {'name': 'Kovalam', 'lat': 8.4015, 'lng': 76.9785},
            {'name': 'Vizhinjam', 'lat': 8.3915, 'lng': 76.9685},
            {'name': 'Pothencode', 'lat': 8.4515, 'lng': 77.0185},
            {'name': 'Kazhakuttam', 'lat': 8.5615, 'lng': 76.8785},
            {'name': 'Technopark', 'lat': 8.5615, 'lng': 76.8385},
            {'name': 'Kariyavattom', 'lat': 8.5815, 'lng': 76.8185},
            {'name': 'Kattakkada', 'lat': 8.4015, 'lng': 76.8585},
            {'name': 'Nedumangad', 'lat': 8.4015, 'lng': 76.9785},
            {'name': 'Attingal', 'lat': 8.5815, 'lng': 76.8585},
            {'name': 'Varkala', 'lat': 8.7515, 'lng': 76.7185},
            {'name': 'Kollam', 'lat': 8.8815, 'lng': 76.5785},
            {'name': 'Kochuveli', 'lat': 8.5415, 'lng': 76.9185},
            {'name': 'Mangalapuram', 'lat': 8.4615, 'lng': 76.9585},
            {'name': 'Peyad', 'lat': 8.4715, 'lng': 76.9385},
        ]},
        # Mysore
        {'city': 'Mysore', 'lat': 12.2958, 'lon': 76.6394, 'areas': [
            {'name': 'Mysore Palace', 'lat': 12.2958, 'lng': 76.6394},
            {'name': 'Devaraja Market', 'lat': 12.3115, 'lng': 76.6285},
            {'name': 'Sayyaji Rao Road', 'lat': 12.3015, 'lng': 76.6185},
            {'name': 'St Philomena College', 'lat': 12.3215, 'lng': 76.6385},
            {'name': 'KRS Road', 'lat': 12.2815, 'lng': 76.6485},
            {'name': 'Vijayanagar', 'lat': 12.2915, 'lng': 76.6585},
            {'name': 'Gokulam', 'lat': 12.2715, 'lng': 76.6185},
            {'name': 'Jayanagar', 'lat': 12.2915, 'lng': 76.6085},
            {'name': 'Santhosapuram', 'lat': 12.3015, 'lng': 76.6685},
            {'name': 'Nazarbad', 'lat': 12.3215, 'lng': 76.6185},
            {'name': 'Lakshmipuram', 'lat': 12.3315, 'lng': 76.6085},
            {'name': 'Kumarswamy Layout', 'lat': 12.2615, 'lng': 76.6385},
            {'name': 'Yadavagiri', 'lat': 12.3115, 'lng': 76.6485},
            {'name': 'Bogadi', 'lat': 12.2415, 'lng': 76.6585},
            {'name': 'Hootagalli', 'lat': 12.2515, 'lng': 76.6785},
            {'name': 'Belavatha', 'lat': 12.2315, 'lng': 76.6185},
            {'name': 'Ramanuja Road', 'lat': 12.3415, 'lng': 76.6285},
            {'name': 'Chamundipura', 'lat': 12.2615, 'lng': 76.6085},
            {'name': 'Metagalli', 'lat': 12.2815, 'lng': 76.6885},
            {'name': 'Belakavadi', 'lat': 12.2215, 'lng': 76.6285},
        ]},
        # Guwahati
        {'city': 'Guwahati', 'lat': 26.1445, 'lon': 91.7362, 'areas': [
            {'name': 'Paltan Bazar', 'lat': 26.1445, 'lng': 91.7362},
            {'name': 'GS Road', 'lat': 26.1715, 'lng': 91.7485},
            {'name': 'Bora Service', 'lat': 26.1615, 'lng': 91.7585},
            {'name': 'Zoo Road', 'lat': 26.1515, 'lng': 91.7785},
            {'name': 'Fancy Bazar', 'lat': 26.1315, 'lng': 91.7285},
            {'name': 'Pan Bazar', 'lat': 26.1215, 'lng': 91.7185},
            {'name': 'Railway Station', 'lat': 26.1715, 'lng': 91.7285},
            {'name': 'Dispur', 'lat': 26.1415, 'lng': 91.7885},
            {'name': 'Ganeshguri', 'lat': 26.1315, 'lng': 91.8085},
            {'name': 'Six Mile', 'lat': 26.1215, 'lng': 91.8185},
            {'name': 'Jayanagar', 'lat': 26.1115, 'lng': 91.7985},
            {'name': 'Beltola', 'lat': 26.1015, 'lng': 91.7885},
            {'name': 'Narengi', 'lat': 26.1915, 'lng': 91.7185},
            {'name': 'Amtron', 'lat': 26.1815, 'lng': 91.7385},
            {'name': 'Hengrabari', 'lat': 26.1615, 'lng': 91.7785},
            {'name': 'Lokhra', 'lat': 26.1515, 'lng': 91.8185},
            {'name': 'Ulubari', 'lat': 26.1915, 'lng': 91.7685},
            {'name': 'Bhangagarh', 'lat': 26.1815, 'lng': 91.7985},
            {'name': 'VIP Road', 'lat': 26.1715, 'lng': 91.7585},
            {'name': 'Hatigaon', 'lat': 26.0615, 'lng': 91.8085},
        ]},
        # Srinagar
        {'city': 'Srinagar', 'lat': 34.0837, 'lon': 74.7973, 'areas': [
            {'name': 'Lal Chowk', 'lat': 34.0837, 'lng': 74.7973},
            {'name': 'Reshim Bagh', 'lat': 34.0915, 'lng': 74.7885},
            {'name': 'Gulab Bagh', 'lat': 34.0815, 'lng': 74.7785},
            {'name': 'Rajbagh', 'lat': 34.0715, 'lng': 74.7985},
            {'name': 'Karan Nagar', 'lat': 34.0615, 'lng': 74.7885},
            {'name': 'Soura', 'lat': 34.1015, 'lng': 74.8085},
            {'name': 'Shalbagh', 'lat': 34.0915, 'lng': 74.8185},
            {'name': 'Sanat Nagar', 'lat': 34.0815, 'lng': 74.8285},
            {'name': 'Jawahar Nagar', 'lat': 34.0715, 'lng': 74.8185},
            {'name': 'Baba Demb', 'lat': 34.1115, 'lng': 74.7885},
            {'name': 'Dalgate', 'lat': 34.1115, 'lng': 74.7985},
            {'name': 'Safa Kadal', 'lat': 34.0715, 'lng': 74.7685},
            {'name': 'Qamarwari', 'lat': 34.0515, 'lng': 74.7685},
            {'name': 'Mamun', 'lat': 34.0415, 'lng': 74.7785},
            {'name': 'Batamaloo', 'lat': 34.0315, 'lng': 74.7985},
            {'name': 'Chanapora', 'lat': 34.1215, 'lng': 74.7685},
            {'name': 'Rawalpora', 'lat': 34.1315, 'lng': 74.7785},
            {'name': 'Shahr-e-Khas', 'lat': 34.0615, 'lng': 74.8085},
            {'name': 'Hazratbal', 'lat': 34.1215, 'lng': 74.8285},
            {'name': 'Brein', 'lat': 34.1415, 'lng': 74.8185},
        ]},
        # Jodhpur
        {'city': 'Jodhpur', 'lat': 26.2389, 'lon': 73.0243, 'areas': [
            {'name': 'Clock Tower', 'lat': 26.2389, 'lng': 73.0243},
            {'name': 'Sardar Market', 'lat': 26.2515, 'lng': 73.0285},
            {'name': 'Umaid Chowk', 'lat': 26.2615, 'lng': 73.0185},
            {'name': 'Ratanada', 'lat': 26.2415, 'lng': 73.0085},
            {'name': 'Jodhpur Railway', 'lat': 26.2715, 'lng': 73.0285},
            {'name': 'Paota', 'lat': 26.2315, 'lng': 73.0385},
            {'name': 'Chandpole', 'lat': 26.2215, 'lng': 73.0185},
            {'name': 'Nai Sarak', 'lat': 26.2115, 'lng': 73.0285},
            {'name': 'Ratanada Sector', 'lat': 26.2515, 'lng': 73.0085},
            {'name': 'Bhawani Singh', 'lat': 26.2615, 'lng': 73.0385},
            {'name': 'Sohan Singh', 'lat': 26.2815, 'lng': 73.0485},
            {'name': 'Malsar', 'lat': 26.2915, 'lng': 73.0585},
            {'name': 'Mandore', 'lat': 26.3215, 'lng': 73.0285},
            {'name': 'Bhopalgarh', 'lat': 26.1915, 'lng': 72.9985},
            {'name': 'Sangaria', 'lat': 26.4615, 'lng': 74.0285},
            {'name': 'Phalodi', 'lat': 27.1285, 'lng': 72.3685},
            {'name': 'Pali', 'lat': 25.7715, 'lng': 73.3185},
            {'name': 'Balotra', 'lat': 25.9815, 'lng': 72.2385},
            {'name': 'Barmer', 'lat': 25.7415, 'lng': 71.3985},
            {'name': 'Jaisalmer', 'lat': 26.9215, 'lng': 70.9085},
        ]},
    ]

    charger_types = ['DC Fast', 'AC Type 2', 'AC/DC Fast', 'Type 2', 'CCS', 'CHAdeMO']

    stations = []
    station_id = 1

    for city_data in cities_data:
        city = city_data['city']
        for area in city_data['areas']:
            # Generate 3-5 stations per area for more coverage
            num_stations = random.randint(3, 5)
            for i in range(num_stations):
                # Add small random offset for multiple stations in same area
                lat = area['lat'] + random.uniform(-0.015, 0.015)
                lon = area['lng'] + random.uniform(-0.015, 0.015)

                total_slots = random.randint(2, 10)
                available_slots = random.randint(1, max(1, total_slots))
                charger_type = random.choice(charger_types)

                if 'fast' in charger_type.lower() or 'dc' in charger_type.lower() or 'ccs' in charger_type.lower():
                    price = random.randint(15, 30)
                else:
                    price = random.randint(8, 18)

                if available_slots == total_slots:
                    color = 'green'
                elif available_slots > 0:
                    color = 'yellow'
                else:
                    color = 'red'

                stations.append({
                    'id': f'india_{station_id}',
                    'name': f'{area["name"]} EV Station {i+1}',
                    'address': f'{area["name"]}, {city}',
                    'latitude': lat,
                    'longitude': lon,
                    'total_slots': total_slots,
                    'available_slots': available_slots,
                    'charger_type': charger_type,
                    'price_per_hour': price,
                    'status': 'active',
                    'color': color,
                    'operator': 'EV Charging Network',
                })
                station_id += 1

    return stations

def get_all_sample_stations():
    """Get all sample stations"""
    return get_all_india_stations_data()

@app.route('/api/book', methods=['POST'])
def book_slot():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Please login first'})

    data = request.json
    station_id = data.get('station_id')

    # For sample stations and TomTom stations, save the booking in database
    if station_id and (station_id.startswith('sample_') or station_id.startswith('india_') or station_id.startswith('tomtom_')):
        # Store booking in database
        conn = get_db()
        cursor = conn.cursor()

        try:
            created_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            cursor.execute('''
                INSERT INTO bookings (user_id, station_id, slot_id, date, start_time, end_time, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (session['user_id'], station_id, data['slot_id'], data['date'],
                  data['start_time'], data['end_time'], 'confirmed', created_at))

            conn.commit()
            return jsonify({'success': True, 'message': 'Booking confirmed!'})
        except Exception as e:
            conn.rollback()
            return jsonify({'success': False, 'message': str(e)})
        finally:
            conn.close()

    # For database stations
    conn = get_db()
    cursor = conn.cursor()

    try:
        created_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        cursor.execute('''
            INSERT INTO bookings (user_id, station_id, slot_id, date, start_time, end_time, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (session['user_id'], station_id, data['slot_id'], data['date'],
              data['start_time'], data['end_time'], 'confirmed', created_at))

        conn.commit()
        return jsonify({'success': True, 'message': 'Booking confirmed!'})
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': str(e)})
    finally:
        conn.close()

@app.route('/api/my-bookings', methods=['GET'])
def my_bookings():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Please login first'})

    conn = get_db()
    cursor = conn.cursor()

    # Get bookings from database
    cursor.execute('''
        SELECT b.*, s.name as station_name, s.address as station_address
        FROM bookings b
        LEFT JOIN stations s ON b.station_id = s.id
        WHERE b.user_id = ?
        ORDER BY b.date DESC, b.start_time DESC
    ''', (session['user_id'],))

    bookings = cursor.fetchall()
    conn.close()

    result = []
    for b in bookings:
        # If station not found in DB, get from sample data or TomTom
        station_name = b['station_name']
        station_address = b['station_address']

        station_id = b['station_id']
        if station_id and (str(station_id).startswith('sample_') or str(station_id).startswith('india_') or str(station_id).startswith('tomtom_')):
            # Try to get from sample stations
            all_samples = get_all_sample_stations()
            for s in all_samples:
                if s['id'] == station_id:
                    station_name = s['name']
                    station_address = s['address']
                    break
            # If not found in sample, try TomTom stations
            if not station_name:
                tomtom_stations = get_tomtom_hyderabad_stations()
                for s in tomtom_stations:
                    if s['id'] == station_id:
                        station_name = s['name']
                        station_address = s['address']
                        break

        result.append({
            'id': b['id'],
            'station_id': b['station_id'],
            'station_name': station_name or 'Unknown Station',
            'station_address': station_address or 'Hyderabad',
            'date': b['date'],
            'start_time': b['start_time'],
            'end_time': b['end_time'],
            'status': b['status'],
            'created_at': b['created_at']
        })

    return jsonify(result)

@app.route('/api/cancel-booking/<int:booking_id>', methods=['POST'])
def cancel_booking(booking_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Please login first'})

    conn = get_db()
    cursor = conn.cursor()

    try:
        cursor.execute("UPDATE bookings SET status = 'cancelled' WHERE id = ?", (booking_id,))
        conn.commit()
        return jsonify({'success': True, 'message': 'Booking cancelled successfully'})
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': str(e)})
    finally:
        conn.close()

# Station Owner APIs

@app.route('/api/owner/stations', methods=['GET'])
def owner_stations():
    if 'user_id' not in session or session['user_role'] != 'owner':
        return jsonify({'success': False, 'message': 'Unauthorized'})

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM stations WHERE owner_id = ?", (session['user_id'],))
    stations = cursor.fetchall()
    conn.close()

    result = []
    for s in stations:
        result.append({
            'id': s['id'],
            'name': s['name'],
            'address': s['address'],
            'latitude': s['latitude'],
            'longitude': s['longitude'],
            'total_slots': s['total_slots'],
            'available_slots': s['available_slots'],
            'charger_type': s['charger_type'],
            'price_per_hour': s['price_per_hour'],
            'status': s['status'],
            'approved': s['approved']
        })

    return jsonify(result)

@app.route('/api/owner/add-station', methods=['POST'])
def add_station():
    if 'user_id' not in session or session['user_role'] != 'owner':
        return jsonify({'success': False, 'message': 'Unauthorized'})

    data = request.json
    conn = get_db()
    cursor = conn.cursor()

    try:
        cursor.execute('''
            INSERT INTO stations (name, address, latitude, longitude, total_slots, available_slots,
                                charger_type, price_per_hour, status, owner_id, approved)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
        ''', (data['name'], data['address'], data['latitude'], data['longitude'],
              data['total_slots'], data['total_slots'], data['charger_type'],
              data['price_per_hour'], 'active', session['user_id']))

        conn.commit()
        return jsonify({'success': True, 'message': 'Station added successfully!'})
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': str(e)})
    finally:
        conn.close()

@app.route('/api/owner/station-bookings/<int:station_id>', methods=['GET'])
def station_bookings(station_id):
    if 'user_id' not in session or session['user_role'] != 'owner':
        return jsonify({'success': False, 'message': 'Unauthorized'})

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        SELECT b.*, u.name as user_name, u.email as user_email, s.name as station_name
        FROM bookings b
        JOIN users u ON b.user_id = u.id
        JOIN stations s ON b.station_id = s.id
        WHERE b.station_id = ?
        ORDER BY b.date DESC, b.start_time DESC
    ''', (station_id,))

    bookings = cursor.fetchall()
    conn.close()

    result = []
    for b in bookings:
        result.append({
            'id': b['id'],
            'user_name': b['user_name'],
            'user_email': b['user_email'],
            'station_name': b['station_name'],
            'date': b['date'],
            'start_time': b['start_time'],
            'end_time': b['end_time'],
            'status': b['status']
        })

    return jsonify(result)

@app.route('/api/owner/update-slot', methods=['POST'])
def update_slot():
    if 'user_id' not in session or session['user_role'] != 'owner':
        return jsonify({'success': False, 'message': 'Unauthorized'})

    return jsonify({'success': True, 'message': 'Slot updated'})

# Admin APIs

@app.route('/api/admin/users', methods=['GET'])
def admin_users():
    if 'user_id' not in session or session['user_role'] != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'})

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, email, role FROM users")
    users = cursor.fetchall()
    conn.close()

    result = [{'id': u['id'], 'name': u['name'], 'email': u['email'], 'role': u['role']} for u in users]

    return jsonify(result)

@app.route('/api/admin/stations', methods=['GET'])
def admin_stations():
    if 'user_id' not in session or session['user_role'] != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'})

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        SELECT s.*, u.name as owner_name, u.email as owner_email
        FROM stations s
        JOIN users u ON s.owner_id = u.id
    ''')
    stations = cursor.fetchall()
    conn.close()

    result = []
    for s in stations:
        result.append({
            'id': s['id'],
            'name': s['name'],
            'address': s['address'],
            'latitude': s['latitude'],
            'longitude': s['longitude'],
            'total_slots': s['total_slots'],
            'available_slots': s['available_slots'],
            'charger_type': s['charger_type'],
            'price_per_hour': s['price_per_hour'],
            'status': s['status'],
            'approved': s['approved'],
            'owner_name': s['owner_name'],
            'owner_email': s['owner_email']
        })

    return jsonify(result)

@app.route('/api/admin/approve-station/<int:station_id>', methods=['POST'])
def approve_station(station_id):
    if 'user_id' not in session or session['user_role'] != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'})

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE stations SET approved = 1 WHERE id = ?", (station_id,))
    conn.commit()
    conn.close()

    return jsonify({'success': True, 'message': 'Station approved'})

@app.route('/api/admin/reject-station/<int:station_id>', methods=['POST'])
def reject_station(station_id):
    if 'user_id' not in session or session['user_role'] != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'})

    return jsonify({'success': True, 'message': 'Station rejected'})

@app.route('/api/admin/all-bookings', methods=['GET'])
def admin_all_bookings():
    if 'user_id' not in session or session['user_role'] != 'admin':
        return jsonify({'success': False, 'message': 'Unauthorized'})

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        SELECT b.*, u.name as user_name, u.email as user_email, s.name as station_name
        FROM bookings b
        JOIN users u ON b.user_id = u.id
        JOIN stations s ON b.station_id = s.id
        ORDER BY b.date DESC, b.start_time DESC
    ''')

    bookings = cursor.fetchall()
    conn.close()

    result = []
    for b in bookings:
        result.append({
            'id': b['id'],
            'user_name': b['user_name'],
            'user_email': b['user_email'],
            'station_name': b['station_name'],
            'date': b['date'],
            'start_time': b['start_time'],
            'end_time': b['end_time'],
            'status': b['status'],
            'created_at': b['created_at']
        })

    return jsonify(result)

@app.route('/api/filter-stations', methods=['GET'])
def filter_stations():
    # For now, return sample stations
    return get_sample_stations()

if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)
