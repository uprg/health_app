from fastapi import FastAPI, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.exceptions import HTTPException
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
import requests
import sqlite3
from dotenv import load_dotenv
import os
from datetime import datetime, timedelta, date

load_dotenv()

app = FastAPI()

# Configure templates directory
templates = Jinja2Templates(directory="templates")

# Configure static files
# app.mount("/static", StaticFiles(directory="static"), name="static")


conn = sqlite3.connect('auth.db')

cursor = conn.cursor()

cursor.execute('''
    CREATE TABLE IF NOT EXISTS auth (
        id INT,
        access_token TEXT,
        refresh_token TEXT
    )
''')

conn.commit()
conn.close()

json_headers = {"Content-Type": "application/json"}


def health_data(access_token, datatype, datatype_key, unit_key):
    print("health data func\n")
    today = date.today()
    previous_10th_day = today - timedelta(days=10)

    datapoints = requests.post(
        url=f"https://health.googleapis.com/v4/users/me/dataTypes/{datatype}/dataPoints:dailyRollUp",
        headers={"Authorization": f"Bearer {access_token}"},
        json={
            "range": {
                "start": {"date": {"year": previous_10th_day.year, "month": previous_10th_day.month, "day": previous_10th_day.day}},
                "end": {"date": {"year": today.year, "month": today.month, "day": today.day}}
            },
            "windowSizeDays": 1
        }
    ).json()

    print(datapoints)

    if "error" in datapoints:
        return {"error": "not valid"}


    labels = []
    values = []

    cdata = {}

    for i in datapoints["rollupDataPoints"]:
        labels.append(f"{i["civilStartTime"]["date"]["day"]}/{i["civilStartTime"]["date"]["month"]}/{i["civilStartTime"]["date"]["year"]}")
        values.append(f"{i[datatype_key][unit_key]}")

    labels.sort(key=lambda s: datetime.strptime(s, "%d/%m/%Y"))
    values.reverse()

    cdata["labels"] = labels
    cdata["values"] = values

    return cdata



@app.get("/")
def home():
    print("/\n")
    conn = sqlite3.connect('auth.db')
    cursor = conn.cursor()

    cursor.execute('''
        SELECT * FROM auth
        WHERE id = ?
    ''',
    (1,))

    row = cursor.fetchone()

    if row is None:
        conn.commit()
        conn.close()

        return RedirectResponse(
            url="/login",
            status_code=302
        )
    else:
        conn.commit()
        conn.close()

        return RedirectResponse(
            url="/graph",
            status_code=302
        )


@app.get("/login")
def login(request: Request):
    print("/login\n")
    return templates.TemplateResponse(
        request=request,
        name="login.html",
    )


@app.get("/details")
def get_login_details():
    print("/details\n")

    client_id = os.environ.get("CLIENT_ID")
    redirect_uri = os.environ.get("REDIRECT_URI")
    response_type = os.environ.get("RESPONSE_TYPE")
    scope = os.environ.get("HEALTH_API_SCOPES")

    if client_id is None or redirect_uri is None or response_type is None or scope is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "Auth Creds Missing"},
            headers=json_headers
        )
    
    response =  {
        "url": "https://accounts.google.com/o/oauth2/v2/auth",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": response_type,
        "scope": scope
    }

    return JSONResponse(
        content=response,
        status_code=status.HTTP_200_OK,
        headers=json_headers
    )


@app.get("/callback")
def callback(request: Request):
    print("/callback\n")
    code = request.query_params.get("code")
    req = requests.post(
        url="https://oauth2.googleapis.com/token",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={
            "code": code,
            "client_secret": os.environ.get("CLIENT_SECRET"),
            "client_id": os.environ.get("CLIENT_ID"),
            "redirect_uri": os.environ.get("REDIRECT_URI"),
            "grant_type": os.environ.get("GRANT_TYPE")
        }
    )

    creds = req.json()

    # print(creds)
    
    access_token = creds["access_token"]

    conn = sqlite3.connect('auth.db')
    cursor = conn.cursor()

    cursor.execute('''
        SELECT * FROM auth
        WHERE id = ?
    ''',
    (1,))

    row = cursor.fetchone()

    if row is None:
        cursor.execute('''
            INSERT INTO auth (id, access_token)
            VALUES (?, ?)
        ''',
        (1,access_token))
    else:
        cursor.execute('''
            UPDATE auth SET access_token = ? WHERE id = ?
        ''',
        (access_token, 1))

    conn.commit()
    conn.close()

    return RedirectResponse(
        url="/graph",
        status_code=302
    )



@app.get("/graph")
def get_graph(request: Request):
    print("/graph\n")

    conn = sqlite3.connect('auth.db')
    cursor = conn.cursor()

    cursor.execute('''
        SELECT * FROM auth
        WHERE id = ?
    ''',
    (1,))

    row = cursor.fetchone()

    if row is None:
        conn.commit()
        conn.close()

        return RedirectResponse(
            url="/login",
            status_code=302
        )
    else:
        access_token = row[1]

        calories_data = health_data(access_token=access_token, datatype="total-calories", datatype_key="totalCalories", unit_key="kcalSum")
        steps_data = health_data(access_token=access_token, datatype="steps", datatype_key="steps", unit_key="countSum")

        if "error" in calories_data or "error" in steps_data:
            print("test\n")
            conn.commit()
            conn.close()

            return RedirectResponse(
                url="/login",
                status_code=302
            )

        conn.commit()
        conn.close()

    data_poins = {"calories": calories_data, "steps": steps_data}

    return templates.TemplateResponse(
        request=request,
        name="graph.html",
        context={"data_points": data_poins}
    )