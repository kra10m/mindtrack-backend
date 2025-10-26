# MindTrack Backend

This is the Flask backend API for the MindTrack habit tracker app.

## Features

- User registration and secure login (hashed passwords)
- Add, edit, and delete habits per user
- Daily habit check-ins with streak calculation
- Automatic analytics: streaks, weekly averages, motivational messages
- RESTful JSON endpoints
- CORS enabled for frontend integration

## Getting Started

  1. **Clone the repository**  

  2. **Install dependencies**  
     *(Set up a virtual environment if you want)*

  3. **Run the backend**


The API will be available at http://localhost:5000

## API Endpoints

- `POST   /api/register` - Create user
- `POST   /api/login` - Login user
- `POST   /api/logout` - Logout
- `GET    /api/habits` - List all habits (for logged in user)
- `POST   /api/habits` - Add new habit
- `POST   /api/habits/<habit_id>/checkin` - Daily check-in
- `GET    /api/progress` - Get progress and analytics

See [frontend repo](https://github.com/kra10m/mindtrack-frontend) for UI.

## License

MIT
