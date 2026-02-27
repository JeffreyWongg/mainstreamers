# 🏀 Mainstreamers

> A fantasy basketball tool that identifies daily **streamers** by analyzing NBA stats, usage rates, and matchup difficulty to maximize ESPN Standard Fantasy Points.

## 📖 Introduction
Mainstreamers is a robust, automated platform designed to give fantasy basketball managers the essential edge they need. It continuously pulls real-time data from the NBA API, processes the daily slate of games, evaluates back-to-back resting risks, and synthesizes a **Streamer Score** for every available player based on matchup difficulty and custom scoring logic. 

Whether you play in a standard ESPN league or use customized scoring weights, Mainstreamers visually presents the best free agent pick-ups in a beautiful, dark-themed Streamlit dashboard.

## 🛠 Tech Stack
- **Frontend / UI:** [Streamlit](https://streamlit.io/) (Interactive dashboard, dynamic live countdowns, custom CSS)
- **Backend Core:** Python 3, Object-Oriented Architecture
- **Data Access:** `nba_api` and `requests`
- **Data Manipulation:** `pandas`
- **Automation / Scheduling:** `APScheduler` (Hourly data refresh and ingestion jobs)
- **Persistence:** Local SQLite database

## ✨ Features
- **Live Streamer Rankings:** Discover the top streaming candidates for today's games automatically.
- **Dynamic Lock Timer:** Live countdown tracking the roster lock deadline based on tip-off times.
- **Customizable Scoring Weights:** Tailor the predictions directly to your league's specific settings via the sidebar (PTS, REB, AST, STL, BLK, TO, 3PM).
- **Advanced Filtering:** Fine-tune recommendations by position, minimum minutes per game, and maximum ownership percentage.
- **"Why?" Badges:** Visual indicators immediately explaining *why* a player is recommended:
  - 🟢 **Soft Matchup:** Opponent is defensively weak against the player's position.
  - 🟡 **Usage Spike:** Increased role or stepping up for an injury.
  - 🔵 **Rest Edge:** The opponent is winded playing on a back-to-back.
  - 🟠 **Hot Streak:** Recent surge in Fantasy Point production over the last 5 games.
- **Schedule Awareness:** Automatically detects back-to-back situations and identifies next-day rollover slates.

## 🚀 How to Run Locally

### Prerequisites
- **Python 3.9+** installed on your system.
- Git installed.

### Mac / Linux Instructions
1. **Clone the repository:**
   ```bash
   git clone <your-repo-url>
   cd mainstreamers
   ```
2. **Create and activate a virtual environment:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```
3. **Install the dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
4. **Run the Streamlit app:**
   ```bash
   streamlit run app.py
   ```
   *The dashboard will automatically open in your default browser at `http://localhost:8501`.*

### Windows Instructions
1. **Clone the repository:**
   ```cmd
   git clone <your-repo-url>
   cd mainstreamers
   ```
2. **Create and activate a virtual environment:**
   ```cmd
   python -m venv venv
   venv\Scripts\activate
   ```
3. **Install the dependencies:**
   ```cmd
   pip install -r requirements.txt
   ```
4. **Run the Streamlit app:**
   ```cmd
   streamlit run app.py
   ```
   *The dashboard will automatically open in your default browser at `http://localhost:8501`.*

## 📂 Project Structure
```text
mainstreamers/
├── app.py                     # Streamlit entry point (UI & Layout)
├── requirements.txt           # Python dependencies (Streamlit, Pandas, nba_api, etc.)
├── ARCHITECTURE.md            # In-depth architectural layout & data flow diagram
├── mainstreamers/             # Core Python package
│   ├── models/                # Core Data classes (Player, DailySchedule, TeamMatchup)
│   ├── services/              # Business logic (DataFetcher, ScoringEngine, Filters)
│   └── db/                    # SQLite database persistence layer
└── tests/                     # Automated test suite
```

## 📈 Future Roadmap
- `DataFetcher` enhancements caching & rate-limiting with the NBA API.
- Expanding Streamlit UI to feature historical context charts and detailed player cards.
- Adding comprehensive database schema migrations.
- Pytest coverage expansion for comprehensive ranking logic validation.
