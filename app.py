import os
import threading
import uuid

import requests
from concurrent.futures import ThreadPoolExecutor

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from script import InstaAutomation, extract_users_from_json

BASE_URL = 'https://www.instagram.com/'
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.secret_key = 'insta-ai-session-secret'

JOBS = {}

PROFILE_PIC_HEADERS = {
    "x-ig-app-id": "936619743392459",
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
}


def save_upload(file):
    path = os.path.join(UPLOAD_DIR, f"{uuid.uuid4().hex}_{file.filename}")
    file.save(path)
    return path


def fetch_profile_pic(username):
    url = f"https://www.instagram.com/api/v1/users/web_profile_info/?username={username}"
    try:
        r = requests.get(url, headers=PROFILE_PIC_HEADERS, timeout=10)
        r.raise_for_status()
        user = r.json().get("data", {}).get("user")
        if user:
            return user.get("profile_pic_url_hd") or user.get("profile_pic_url")
    except Exception:
        pass
    return None


def fetch_profile_pics(users):
    pics = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = ex.map(lambda u: (u, fetch_profile_pic(u)), users)
    for username, url in results:
        pics[username] = url
    return pics


def run_automation(job_id):
    job = JOBS[job_id]

    def status_callback(msg):
        job['messages'].append(msg)

    try:
        automation = InstaAutomation(
            BASE_URL,
            username=job['username'],
            password=job['password'],
            tfa='yes',
            option=job['option'],
            unfollow_list=job.get('unfollow_list', []),
            follow_list=job.get('follow_list', []),
            status_callback=status_callback,
        )
        automation.close()
        job['status'] = 'completed'
    except Exception as e:
        job['status'] = 'failed'
        job['messages'].append(f"Error: {e}")


def start_job(job_id):
    thread = threading.Thread(target=run_automation, args=(job_id,), daemon=True)
    thread.start()


@app.route('/')
def index():
    return render_template('login.html')


@app.route('/login', methods=['POST'])
def login():
    session['username'] = request.form.get('username', '').strip()
    session['password'] = request.form.get('password', '')
    if not session['username'] or not session['password']:
        return redirect(url_for('index'))
    return redirect(url_for('dashboard'))


@app.route('/dashboard', methods=['GET', 'POST'])
def dashboard():
    if 'username' not in session:
        return redirect(url_for('index'))
    if request.method == 'POST':
        option = int(request.form.get('option', 1))
        raw_list = [u.strip() for u in request.form.get('usernames', '').split(',') if u.strip()]

        unfollow_list = []
        follow_list = []

        try:
            if option in (1, 2, 3):
                following_file = request.files.get('following')
                followers_file = request.files.get('followers')
                if option in (1, 2) and (not following_file or not followers_file):
                    return render_template('dashboard.html', error="Please upload both JSON files.")
                if option == 3 and not followers_file:
                    return render_template('dashboard.html', error="Please upload followers.json.")

                following = extract_users_from_json(
                    save_upload(following_file), "relationships_following"
                ) if option in (1, 2) else set()
                followers = extract_users_from_json(save_upload(followers_file), "relationships_followers")

                if option in (1, 2):
                    unfollow_list = sorted(following - followers)
                elif option == 3:
                    follow_list = sorted(followers)
            elif option == 4:
                unfollow_list = raw_list
            elif option == 5:
                follow_list = raw_list
            else:
                return render_template('dashboard.html', error="Invalid option.")
        except ValueError as e:
            return render_template('dashboard.html', error=str(e))

        if option in (1, 2, 4) and not unfollow_list:
            return render_template('dashboard.html', error="No users to unfollow.")
        if option in (3, 5) and not follow_list:
            return render_template('dashboard.html', error="No users to follow.")

        job_id = uuid.uuid4().hex
        JOBS[job_id] = {
            'status': 'running',
            'messages': [],
            'unfollow_list': unfollow_list,
            'follow_list': follow_list,
            'excluded': [],
            'username': session.get('username'),
            'password': session.get('password'),
            'option': option,
        }
        start_job(job_id)
        return redirect(url_for('status', job_id=job_id))
    return render_template('dashboard.html')


@app.route('/review/<job_id>', methods=['GET', 'POST'])
def review(job_id):
    job = JOBS.get(job_id)
    if not job or job.get('status') != 'review':
        return redirect(url_for('index'))

    if request.method == 'POST':
        excluded = list(request.form.getlist('exclude'))
        job['unfollow_list'] = [u for u in job['unfollow_list'] if u not in excluded]
        job['excluded'] = excluded
        job['status'] = 'running'
        start_job(job_id)
        return redirect(url_for('status', job_id=job_id))

    if 'pics' not in job:
        job['pics'] = fetch_profile_pics(job['unfollow_list'])
    users = [{'username': u, 'pic': job['pics'].get(u)} for u in job['unfollow_list']]
    return render_template('review.html', job_id=job_id, users=users,
                           option=job.get('option'))


@app.route('/status/<job_id>')
def status(job_id):
    job = JOBS.get(job_id)
    if not job:
        return redirect(url_for('index'))
    return render_template('status.html', job_id=job_id)


@app.route('/job/<job_id>')
def job(job_id):
    return jsonify(JOBS.get(job_id, {'status': 'not_found', 'messages': [], 'unfollow_list': []}))


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


if __name__ == "__main__":
    app.run(host='127.0.0.1', port=5000, debug=True)
