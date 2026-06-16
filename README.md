# ChargeNavigator — EV Charging Station Locator

ChargeNavigator is a smart EV charging station locator and slot booking platform designed to help electric vehicle users plan efficient journeys. It provides real-time route planning, nearby charging station discovery, and intelligent slot booking to reduce waiting time and improve travel convenience.

## Features

- **Interactive Route Planning** 
  Find the best route between source and destination with real-time navigation support.

- **Nearby Charging Station Detection**  
  Displays EV charging stations along the selected route.

- **Slot Booking System**  
  Allows users to reserve charging slots in advance.

- **Real-Time Availability Tracking**  
  Shows whether a station is free, occupied, or booked.

- **Shortest Path Computation**  
  Uses graph-based algorithms for optimized routing.

- **Traffic-Aware Navigation**  
  Integrates real-time traffic conditions for better travel planning.

## Tech Stack

- **Backend:** Flask, Python  
- **APIs:** TomTom Maps API, REST APIs  
- **Frontend:** HTML, CSS, JavaScript  
- **Algorithms:** Dijkstra’s Algorithm  
- **Database:** (Add if used)

## System Workflow

1. User enters source and destination.
2. System converts locations into coordinates.
3. Calculates the shortest route.
4. Identifies charging stations along the route.
5. Displays availability status.
6. User can book a charging slot.
7. Navigation continues after booking.

## Project Structure

```bash
ChargeNavigator/
│── app.py              # Main Flask application
│── templates/          # HTML files
│── static/             # CSS, JS, images
│── utils/              # Helper functions
│── requirements.txt    # Dependencies
│── README.md           # Project documentation
```

## Installation

### Clone the repository
```bash
git clone https://github.com/your-username/ChargeNavigator.git
cd ChargeNavigator
```

### Create virtual environment
```bash
python -m venv venv
source venv/bin/activate   # On Linux/Mac
venv\Scripts\activate      # On Windows
```

### Install dependencies
```bash
pip install -r requirements.txt
```

### Add API Keys
Create a `.env` file and add your TomTom API key:

```env
TOMTOM_API_KEY=your_api_key_here
```

### Run the application
```bash
python app.py
```

The app will run on:

```bash
http://127.0.0.1:5000/
```

## Future Enhancements

- AI-based charging slot prediction
- Battery percentage-based recommendations
- Multi-station comparison
- User authentication & booking history
- Mobile app support

## Screenshots

(Add project screenshots here)

## Contributors

- **R. Deepthi**
- **Ch. Poojitha**
- **J. Manasa**

## License

This project is for academic and educational purposes.
