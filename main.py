import time
import os
import json
import random
import re
from datetime import datetime
from threading import Thread
from flask import Flask, request, render_template_string, jsonify
import requests
from urllib.parse import urlencode

app = Flask(__name__)
app.secret_key = os.urandom(24)

@app.after_request
def add_header(response):
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response

sent_messages_log = []
is_sending = False
current_thread = None
login_error_message = ""
fb_session = None
message_count = 0

def get_random_color():
    colors = [
        '#ff0080', '#00ff80', '#8000ff', '#ff8000', '#0080ff', 
        '#80ff00', '#ff0040', '#40ff00', '#0040ff', '#ff4000',
        '#00ff40', '#4000ff', '#ff00c0', '#c0ff00', '#00c0ff',
        '#c000ff', '#ffc000', '#00ffc0', '#ff0060', '#60ff00',
        '#0060ff', '#6000ff', '#ff6000', '#00ff60', '#ff00a0',
        '#a0ff00', '#00a0ff', '#a000ff', '#ffa000', '#00ffa0'
    ]
    return random.choice(colors)

def get_random_gradient():
    gradients = [
        'linear-gradient(135deg, #ff0080, #7928ca)',
        'linear-gradient(135deg, #00ff87, #60efff)',
        'linear-gradient(135deg, #f093fb, #f5576c)',
        'linear-gradient(135deg, #4facfe, #00f2fe)',
        'linear-gradient(135deg, #43e97b, #38f9d7)',
        'linear-gradient(135deg, #fa709a, #fee140)',
        'linear-gradient(135deg, #667eea, #764ba2)',
        'linear-gradient(135deg, #f77062, #fe5196)',
        'linear-gradient(135deg, #30cfd0, #330867)',
        'linear-gradient(135deg, #a8edea, #fed6e3)',
        'linear-gradient(135deg, #ff9a9e, #fecfef)',
        'linear-gradient(135deg, #ffecd2, #fcb69f)',
        'linear-gradient(135deg, #a1c4fd, #c2e9fb)',
        'linear-gradient(135deg, #d299c2, #fef9d7)',
        'linear-gradient(135deg, #89f7fe, #66a6ff)',
    ]
    return random.choice(gradients)

def create_session_with_cookies(cookies_str):
    """Create a session with the provided cookies"""
    global login_error_message
    try:
        session = requests.Session()
        cookies_dict = {}
        
        for item in cookies_str.split(';'):
            item = item.strip()
            if '=' in item:
                key, value = item.split('=', 1)
                cookies_dict[key.strip()] = value.strip()
        
        for key, value in cookies_dict.items():
            session.cookies.set(key, value, domain='.facebook.com')
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Linux; Android 10; SM-G975F) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.120 Mobile Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        }
        session.headers.update(headers)
        
        response = session.get('https://mbasic.facebook.com/', timeout=30)
        
        if 'c_user' in session.cookies.get_dict() or 'c_user' in cookies_dict:
            return session
        else:
            if 'login' in response.url.lower() or 'checkpoint' in response.url.lower():
                login_error_message = "Session expired or account checkpoint"
                return None
            return session
    except Exception as e:
        login_error_message = str(e)
        return None

def create_session_with_token(access_token):
    """Create a session with access token for Graph API"""
    global login_error_message
    try:
        session = requests.Session()
        headers = {
            'User-Agent': 'Mozilla/5.0 (Linux; Android 10; SM-G975F) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.120 Mobile Safari/537.36',
            'Accept': 'application/json',
            'Accept-Language': 'en-US,en;q=0.5',
        }
        session.headers.update(headers)
        session.access_token = access_token
        
        response = session.get(f'https://graph.facebook.com/me?access_token={access_token}', timeout=30)
        if response.status_code == 200:
            return session
        else:
            login_error_message = "Invalid access token"
            return None
    except Exception as e:
        login_error_message = str(e)
        return None

def send_message_mbasic(session, target_id, message, message_type):
    """Send message using mbasic.facebook.com - most reliable method"""
    try:
        if message_type == 'inbox':
            msg_url = f'https://mbasic.facebook.com/messages/thread/{target_id}/'
        else:
            msg_url = f'https://mbasic.facebook.com/messages/thread/{target_id}/'
        
        response = session.get(msg_url, timeout=30)
        
        if response.status_code != 200:
            return False, f"Failed to open chat: HTTP {response.status_code}"
        
        html = response.text
        
        if 'login' in response.url.lower():
            return False, "Session expired - please update cookies"
        
        fb_dtsg = None
        dtsg_patterns = [
            r'name="fb_dtsg" value="([^"]+)"',
            r'"fb_dtsg":"([^"]+)"',
            r'fb_dtsg=([^&"]+)',
        ]
        for pattern in dtsg_patterns:
            match = re.search(pattern, html)
            if match:
                fb_dtsg = match.group(1)
                break
        
        jazoest = None
        jazoest_match = re.search(r'name="jazoest" value="(\d+)"', html)
        if jazoest_match:
            jazoest = jazoest_match.group(1)
        
        form_action = None
        action_patterns = [
            r'action="(/messages/send/[^"]+)"',
            r'action="(https://mbasic\.facebook\.com/messages/send/[^"]+)"',
        ]
        for pattern in action_patterns:
            match = re.search(pattern, html)
            if match:
                form_action = match.group(1)
                if not form_action.startswith('http'):
                    form_action = 'https://mbasic.facebook.com' + form_action
                break
        
        if not form_action:
            form_action = f'https://mbasic.facebook.com/messages/send/?thread_id={target_id}&icm=1'
        
        data = {
            'body': message,
            'send': 'Send',
        }
        
        if fb_dtsg:
            data['fb_dtsg'] = fb_dtsg
        if jazoest:
            data['jazoest'] = jazoest
        
        headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'Origin': 'https://mbasic.facebook.com',
            'Referer': msg_url,
        }
        
        send_response = session.post(form_action, data=data, headers=headers, timeout=30, allow_redirects=True)
        
        if send_response.status_code == 200:
            if 'messages/thread' in send_response.url or 'messages/read' in send_response.url:
                return True, "Message sent successfully"
            elif 'login' in send_response.url.lower():
                return False, "Session expired"
            elif 'checkpoint' in send_response.url.lower():
                return False, "Account checkpoint required"
            else:
                return True, "Message likely sent"
        else:
            return False, f"HTTP {send_response.status_code}"
            
    except requests.exceptions.Timeout:
        return False, "Request timeout"
    except Exception as e:
        return False, str(e)

def send_message_graph_api(session, target_id, message, message_type):
    """Send message using Facebook Graph API with access token"""
    try:
        if not hasattr(session, 'access_token'):
            return False, "No access token available"
        
        url = f'https://graph.facebook.com/v18.0/{target_id}/messages'
        
        data = {
            'message': message,
            'access_token': session.access_token
        }
        
        response = session.post(url, data=data, timeout=30)
        
        if response.status_code == 200:
            return True, "Message sent via Graph API"
        else:
            error_data = response.json() if response.text else {}
            error_msg = error_data.get('error', {}).get('message', f'HTTP {response.status_code}')
            return False, error_msg
            
    except Exception as e:
        return False, str(e)

def send_single_message(session, target_id, message, message_type):
    """Try multiple methods to send message"""
    
    if hasattr(session, 'access_token'):
        success, msg = send_message_graph_api(session, target_id, message, message_type)
        if success:
            return success, msg
    
    return send_message_mbasic(session, target_id, message, message_type)

def send_facebook_message(session, target_id, hater_name, messages, delay, message_type):
    global is_sending, sent_messages_log, message_count
    try:
        index = 0
        while is_sending:
            if hater_name:
                full_message = f"{hater_name} {messages[index]}"
            else:
                full_message = messages[index]
            
            current_time = datetime.now().strftime("%H:%M:%S")
            
            success, error_msg = send_single_message(session, target_id, full_message, message_type)
            
            message_count += 1
            
            if success:
                sent_messages_log.append({
                    'message': full_message,
                    'time': current_time,
                    'status': 'Sent',
                    'color': get_random_color(),
                    'gradient': get_random_gradient(),
                    'count': message_count
                })
            else:
                sent_messages_log.append({
                    'message': f"{full_message[:50]}... - {error_msg}",
                    'time': current_time,
                    'status': 'Failed',
                    'color': '#ff0000',
                    'gradient': 'linear-gradient(135deg, #ff0000, #cc0000)',
                    'count': message_count
                })
            
            if len(sent_messages_log) > 100:
                sent_messages_log = sent_messages_log[-100:]
            
            time.sleep(delay)
            index = (index + 1) % len(messages)
    except Exception as e:
        sent_messages_log.append({
            'message': f"Error: {str(e)}",
            'time': datetime.now().strftime("%H:%M:%S"),
            'status': 'Failed',
            'color': '#ff0000',
            'gradient': 'linear-gradient(135deg, #ff0000, #cc0000)',
            'count': 0
        })

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Facebook Inbox Automation - Ultra Premium</title>
    <link href="https://fonts.googleapis.com/css2?family=Orbitron:wght@400;500;600;700;800;900&family=Rajdhani:wght@300;400;500;600;700&family=Exo+2:wght@300;400;500;600;700;800;900&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css">
    <style>
        :root {
            --primary: #1877f2;
            --neon-cyan: #00f7ff;
            --neon-pink: #ff00d4;
            --neon-green: #00ff88;
            --neon-orange: #ff6600;
            --neon-purple: #aa00ff;
            --neon-yellow: #ffee00;
            --neon-red: #ff0044;
            --dark-bg: #050510;
            --card-bg: rgba(8, 8, 20, 0.95);
        }
        
        * { margin: 0; padding: 0; box-sizing: border-box; }
        
        body {
            font-family: 'Exo 2', sans-serif;
            background: var(--dark-bg);
            min-height: 100vh;
            color: #fff;
            overflow-x: hidden;
        }
        
        .cosmic-bg {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            z-index: 0;
            background: 
                radial-gradient(ellipse at 20% 20%, rgba(24, 119, 242, 0.2) 0%, transparent 40%),
                radial-gradient(ellipse at 80% 30%, rgba(255, 0, 212, 0.15) 0%, transparent 40%),
                radial-gradient(ellipse at 40% 80%, rgba(0, 255, 136, 0.12) 0%, transparent 40%),
                radial-gradient(ellipse at 90% 90%, rgba(170, 0, 255, 0.15) 0%, transparent 40%),
                radial-gradient(ellipse at 10% 70%, rgba(255, 102, 0, 0.12) 0%, transparent 40%);
            animation: cosmicShift 20s ease-in-out infinite;
        }
        
        @keyframes cosmicShift {
            0%, 100% { filter: hue-rotate(0deg) brightness(1); }
            25% { filter: hue-rotate(30deg) brightness(1.1); }
            50% { filter: hue-rotate(60deg) brightness(1); }
            75% { filter: hue-rotate(30deg) brightness(1.1); }
        }
        
        .stars {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            pointer-events: none;
            z-index: 0;
        }
        
        .star {
            position: absolute;
            width: 3px;
            height: 3px;
            background: #fff;
            border-radius: 50%;
            animation: twinkle 3s ease-in-out infinite;
            box-shadow: 0 0 10px #fff, 0 0 20px currentColor;
        }
        
        @keyframes twinkle {
            0%, 100% { opacity: 0.3; transform: scale(1); }
            50% { opacity: 1; transform: scale(1.5); }
        }
        
        .meteors {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            pointer-events: none;
            z-index: 0;
            overflow: hidden;
        }
        
        .meteor {
            position: absolute;
            width: 100px;
            height: 2px;
            background: linear-gradient(90deg, transparent, #fff, #00f7ff);
            border-radius: 50%;
            animation: meteorShoot 4s linear infinite;
            transform: rotate(-45deg);
        }
        
        @keyframes meteorShoot {
            0% { top: -10%; left: 110%; opacity: 1; }
            70% { opacity: 1; }
            100% { top: 110%; left: -10%; opacity: 0; }
        }
        
        .hex-grid {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background-image: 
                linear-gradient(30deg, rgba(24, 119, 242, 0.03) 12%, transparent 12.5%, transparent 87%, rgba(24, 119, 242, 0.03) 87.5%, rgba(24, 119, 242, 0.03)),
                linear-gradient(150deg, rgba(24, 119, 242, 0.03) 12%, transparent 12.5%, transparent 87%, rgba(24, 119, 242, 0.03) 87.5%, rgba(24, 119, 242, 0.03)),
                linear-gradient(30deg, rgba(24, 119, 242, 0.03) 12%, transparent 12.5%, transparent 87%, rgba(24, 119, 242, 0.03) 87.5%, rgba(24, 119, 242, 0.03)),
                linear-gradient(150deg, rgba(24, 119, 242, 0.03) 12%, transparent 12.5%, transparent 87%, rgba(24, 119, 242, 0.03) 87.5%, rgba(24, 119, 242, 0.03));
            background-size: 80px 140px;
            z-index: 0;
        }
        
        .main-container {
            position: relative;
            z-index: 10;
            min-height: 100vh;
            padding: 20px;
            display: flex;
            flex-direction: column;
            align-items: center;
        }
        
        .header {
            text-align: center;
            margin-bottom: 40px;
            padding: 30px;
        }
        
        .logo-wrapper {
            position: relative;
            display: inline-block;
            margin-bottom: 25px;
        }
        
        .logo-glow {
            position: absolute;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            width: 160px;
            height: 160px;
            background: radial-gradient(circle, rgba(24, 119, 242, 0.5) 0%, transparent 70%);
            border-radius: 50%;
            animation: logoGlowPulse 2s ease-in-out infinite;
        }
        
        @keyframes logoGlowPulse {
            0%, 100% { transform: translate(-50%, -50%) scale(1); opacity: 0.5; }
            50% { transform: translate(-50%, -50%) scale(1.3); opacity: 0.8; }
        }
        
        .logo-ring-outer {
            position: absolute;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            width: 150px;
            height: 150px;
            border: 4px solid transparent;
            border-radius: 50%;
            background: conic-gradient(from 0deg, #1877f2, #ff00d4, #00ff88, #ffee00, #aa00ff, #1877f2) border-box;
            -webkit-mask: linear-gradient(#fff 0 0) padding-box, linear-gradient(#fff 0 0);
            mask: linear-gradient(#fff 0 0) padding-box, linear-gradient(#fff 0 0);
            -webkit-mask-composite: xor;
            mask-composite: exclude;
            animation: ringRotate 6s linear infinite;
        }
        
        .logo-ring-inner {
            position: absolute;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            width: 130px;
            height: 130px;
            border: 3px solid transparent;
            border-radius: 50%;
            background: conic-gradient(from 180deg, #00f7ff, #ff0044, #00ff88, #ff6600, #00f7ff) border-box;
            -webkit-mask: linear-gradient(#fff 0 0) padding-box, linear-gradient(#fff 0 0);
            mask: linear-gradient(#fff 0 0) padding-box, linear-gradient(#fff 0 0);
            -webkit-mask-composite: xor;
            mask-composite: exclude;
            animation: ringRotate 4s linear infinite reverse;
        }
        
        @keyframes ringRotate {
            0% { transform: translate(-50%, -50%) rotate(0deg); }
            100% { transform: translate(-50%, -50%) rotate(360deg); }
        }
        
        .logo-icon {
            font-size: 85px;
            background: linear-gradient(135deg, #1877f2 0%, #00f7ff 25%, #ff00d4 50%, #00ff88 75%, #1877f2 100%);
            background-size: 400% 400%;
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            animation: logoGradient 5s ease infinite;
            filter: drop-shadow(0 0 30px rgba(24, 119, 242, 0.8));
            position: relative;
            z-index: 5;
        }
        
        @keyframes logoGradient {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        
        .main-title {
            font-family: 'Orbitron', sans-serif;
            font-size: 3.2rem;
            font-weight: 900;
            background: linear-gradient(90deg, 
                #ff0044, #ff6600, #ffee00, #00ff88, #00f7ff, #aa00ff, #ff00d4, #ff0044);
            background-size: 400% 400%;
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            animation: rainbowTitle 4s linear infinite;
            letter-spacing: 4px;
            text-shadow: 0 0 60px rgba(255, 255, 255, 0.3);
            margin-bottom: 15px;
        }
        
        @keyframes rainbowTitle {
            0% { background-position: 0% 50%; }
            100% { background-position: 400% 50%; }
        }
        
        .subtitle {
            font-family: 'Rajdhani', sans-serif;
            font-size: 1.4rem;
            font-weight: 600;
            background: linear-gradient(90deg, var(--neon-cyan), var(--neon-pink));
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            letter-spacing: 8px;