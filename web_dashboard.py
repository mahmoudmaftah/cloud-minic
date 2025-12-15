#!/usr/bin/env python3
"""
minic Web Dashboard - Real-time container monitoring interface

A Flask-based web dashboard for monitoring and managing minic containers.
Features:
- Real-time container status with auto-refresh
- Resource usage charts (CPU/Memory over time)
- Container lifecycle management (start/stop/pause/resume/delete)
- Interactive terminal with command output
- Memory stress testing and OOM demonstration
- Job execution and tracking
- Container logs viewing
"""

import os
import sys
import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask, jsonify, request, render_template_string
from state import StateManager
from container import Container
from utils import setup_logging, check_root

app = Flask(__name__)
app.config['JSON_SORT_KEYS'] = False

setup_logging()
logger = logging.getLogger(__name__)
state_manager = StateManager()

# Background stats collector
stats_collector_running = False

def start_stats_collector():
    """Background thread to collect stats for all running containers"""
    global stats_collector_running
    stats_collector_running = True

    def collector():
        while stats_collector_running:
            try:
                containers = state_manager.list_containers()
                for c in containers:
                    if c.get('status') == 'running':
                        try:
                            container = Container.load(c.get('container_name'))
                            container.record_stats()
                        except:
                            pass
            except:
                pass
            time.sleep(2)  # Collect every 2 seconds

    thread = threading.Thread(target=collector, daemon=True)
    thread.start()

DASHBOARD_HTML = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>minic Dashboard</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        :root {
            --bg-primary: #0d1117;
            --bg-secondary: #161b22;
            --bg-tertiary: #21262d;
            --text-primary: #c9d1d9;
            --text-secondary: #8b949e;
            --accent-blue: #58a6ff;
            --accent-green: #3fb950;
            --accent-red: #f85149;
            --accent-yellow: #d29922;
            --accent-purple: #a371f7;
            --accent-orange: #f0883e;
            --accent-cyan: #39c5cf;
            --border-color: #30363d;
        }
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            line-height: 1.5;
        }
        .container { max-width: 1400px; margin: 0 auto; padding: 20px; }
        header {
            display: flex; justify-content: space-between; align-items: center;
            padding: 20px 0; border-bottom: 1px solid var(--border-color); margin-bottom: 24px;
        }
        .logo { display: flex; align-items: center; gap: 12px; }
        .logo-icon {
            width: 40px; height: 40px;
            background: linear-gradient(135deg, var(--accent-blue), var(--accent-purple));
            border-radius: 8px; display: flex; align-items: center; justify-content: center; font-size: 20px;
        }
        .logo h1 { font-size: 24px; }
        .logo h1 span { color: var(--text-secondary); font-weight: normal; font-size: 14px; }
        .header-actions { display: flex; gap: 12px; align-items: center; }
        .btn {
            padding: 8px 16px; border-radius: 6px; border: 1px solid var(--border-color);
            background: var(--bg-secondary); color: var(--text-primary); cursor: pointer;
            font-size: 14px; transition: all 0.2s; display: inline-flex; align-items: center; gap: 6px;
        }
        .btn:hover { background: var(--bg-tertiary); border-color: var(--text-secondary); }
        .btn-primary { background: var(--accent-green); border-color: var(--accent-green); color: white; }
        .btn-primary:hover { background: #2ea043; }
        .btn-danger { background: var(--accent-red); border-color: var(--accent-red); color: white; }
        .btn-warning { background: var(--accent-yellow); border-color: var(--accent-yellow); color: black; }
        .btn-sm { padding: 4px 10px; font-size: 12px; }

        .stats-grid { display: grid; grid-template-columns: repeat(6, 1fr); gap: 16px; margin-bottom: 24px; }
        .stat-card {
            background: var(--bg-secondary); border: 1px solid var(--border-color);
            border-radius: 8px; padding: 16px;
        }
        .stat-card h3 { font-size: 11px; color: var(--text-secondary); text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 4px; }
        .stat-card .value { font-size: 28px; font-weight: 600; }
        .stat-card .value.green { color: var(--accent-green); }
        .stat-card .value.red { color: var(--accent-red); }
        .stat-card .value.blue { color: var(--accent-blue); }
        .stat-card .value.yellow { color: var(--accent-yellow); }
        .stat-card .value.orange { color: var(--accent-orange); }
        .stat-card .value.purple { color: var(--accent-purple); }

        .main-grid { display: grid; grid-template-columns: 1fr 450px; gap: 24px; }
        .panel {
            background: var(--bg-secondary); border: 1px solid var(--border-color);
            border-radius: 8px; overflow: hidden;
        }
        .panel-header {
            padding: 12px 16px; border-bottom: 1px solid var(--border-color);
            display: flex; justify-content: space-between; align-items: center;
        }
        .panel-header h2 { font-size: 14px; font-weight: 600; }
        .panel-body { padding: 16px; }

        table { width: 100%; border-collapse: collapse; }
        th, td { padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border-color); }
        th { font-size: 11px; text-transform: uppercase; color: var(--text-secondary); font-weight: 600; background: var(--bg-tertiary); }
        tr:last-child td { border-bottom: none; }
        tr:hover { background: rgba(255,255,255,0.02); }

        .status-badge {
            display: inline-flex; align-items: center; gap: 6px;
            padding: 3px 10px; border-radius: 12px; font-size: 11px; font-weight: 500;
        }
        .status-badge.running { background: rgba(63, 185, 80, 0.15); color: var(--accent-green); }
        .status-badge.paused { background: rgba(210, 153, 34, 0.15); color: var(--accent-yellow); }
        .status-badge.stopped { background: rgba(248, 81, 73, 0.15); color: var(--accent-red); }
        .status-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
        .status-dot.running { animation: pulse-dot 2s infinite; }
        @keyframes pulse-dot { 0%, 100% { opacity: 1; } 50% { opacity: 0.5; } }

        .actions-cell { display: flex; gap: 4px; flex-wrap: wrap; }
        .progress-bar { width: 100px; height: 8px; background: var(--bg-tertiary); border-radius: 4px; overflow: hidden; }
        .progress-bar .fill { height: 100%; border-radius: 4px; transition: width 0.3s; }
        .progress-bar .fill.low { background: var(--accent-green); }
        .progress-bar .fill.medium { background: var(--accent-yellow); }
        .progress-bar .fill.high { background: var(--accent-red); }

        .oom-badge {
            display: inline-flex; align-items: center; gap: 4px;
            padding: 2px 6px; border-radius: 4px; font-size: 10px; font-weight: 600;
            background: rgba(248, 81, 73, 0.2); color: var(--accent-red);
        }
        .pids-badge {
            display: inline-flex; align-items: center; gap: 4px;
            padding: 2px 8px; border-radius: 4px; font-size: 11px;
            background: rgba(88, 166, 255, 0.15); color: var(--accent-blue);
        }

        .chart-container { height: 180px; position: relative; }
        .chart-tabs { display: flex; gap: 8px; margin-bottom: 12px; }
        .chart-tab {
            padding: 6px 12px; border-radius: 4px; font-size: 12px; cursor: pointer;
            background: var(--bg-tertiary); border: 1px solid var(--border-color); color: var(--text-secondary);
        }
        .chart-tab.active { background: var(--accent-blue); color: white; border-color: var(--accent-blue); }

        /* Enhanced Terminal Styles */
        .terminal-panel { margin-top: 24px; }
        .terminal {
            background: #1e1e2e;
            border-radius: 12px;
            overflow: hidden;
            font-family: 'JetBrains Mono', 'Fira Code', 'Monaco', 'Menlo', 'Ubuntu Mono', 'Consolas', monospace;
            box-shadow: 0 8px 32px rgba(0,0,0,0.4);
            border: 1px solid #313244;
        }
        .terminal-header {
            background: linear-gradient(180deg, #313244, #1e1e2e);
            padding: 12px 16px;
            display: flex;
            align-items: center;
            gap: 12px;
            border-bottom: 1px solid #313244;
        }
        .terminal-buttons {
            display: flex;
            gap: 8px;
        }
        .terminal-btn {
            width: 14px; height: 14px; border-radius: 50%;
            border: none; cursor: pointer;
        }
        .terminal-btn.close { background: #f38ba8; }
        .terminal-btn.minimize { background: #f9e2af; }
        .terminal-btn.maximize { background: #a6e3a1; }
        .terminal-title {
            flex: 1;
            text-align: center;
            font-size: 13px;
            color: #6c7086;
            font-weight: 500;
        }
        .terminal-body {
            padding: 16px;
            height: 400px;
            overflow-y: auto;
            background: #11111b;
        }
        .terminal-body::-webkit-scrollbar { width: 8px; }
        .terminal-body::-webkit-scrollbar-track { background: #181825; }
        .terminal-body::-webkit-scrollbar-thumb { background: #313244; border-radius: 4px; }
        .terminal-output {
            font-size: 14px;
            line-height: 1.6;
            white-space: pre-wrap;
            word-wrap: break-word;
        }
        .terminal-line {
            margin-bottom: 4px;
            padding: 2px 0;
        }
        .terminal-line.command {
            color: #cdd6f4;
        }
        .terminal-line.output {
            color: #a6adc8;
        }
        .terminal-line.error {
            color: #f38ba8;
        }
        .terminal-line.success {
            color: #a6e3a1;
        }
        .terminal-line.info {
            color: #89b4fa;
        }
        .terminal-line.warning {
            color: #f9e2af;
        }
        .terminal-prompt {
            display: flex;
            align-items: center;
            margin-top: 12px;
            padding: 8px 0;
        }
        .prompt-user {
            color: #a6e3a1;
            font-weight: 700;
            font-size: 15px;
        }
        .prompt-at {
            color: #cdd6f4;
            font-size: 15px;
        }
        .prompt-container {
            color: #cba6f7;
            font-weight: 700;
            font-size: 15px;
        }
        .prompt-colon {
            color: #cdd6f4;
            font-size: 15px;
        }
        .prompt-path {
            color: #89b4fa;
            font-weight: 700;
            font-size: 15px;
        }
        .prompt-symbol {
            color: #f38ba8;
            margin-left: 6px;
            font-size: 15px;
            font-weight: 700;
        }
        .terminal-input-wrapper {
            display: flex;
            align-items: center;
            flex: 1;
            margin-left: 8px;
        }
        .terminal-input {
            background: transparent;
            border: none;
            color: #cdd6f4;
            font-family: inherit;
            font-size: 16px;
            font-weight: 500;
            flex: 1;
            outline: none;
            caret-color: #f38ba8;
        }
        .terminal-input::placeholder {
            color: #45475a;
        }
        .terminal-select-container {
            display: flex;
            gap: 8px;
            margin-bottom: 16px;
            align-items: center;
            flex-wrap: wrap;
        }
        .terminal-select {
            flex: 1;
            min-width: 200px;
            padding: 10px 14px;
            background: var(--bg-tertiary);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            color: var(--text-primary);
            font-size: 14px;
        }
        .terminal-connect-btn {
            padding: 10px 24px;
            font-weight: 500;
        }
        .terminal-status {
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 13px;
            color: var(--text-secondary);
        }
        .terminal-status-dot {
            width: 10px;
            height: 10px;
            border-radius: 50%;
        }
        .terminal-status-dot.connected { background: var(--accent-green); box-shadow: 0 0 8px var(--accent-green); }
        .terminal-status-dot.disconnected { background: var(--accent-red); }

        /* Memory stress button */
        .stress-btn {
            background: linear-gradient(135deg, #f38ba8, #cba6f7);
            border: none;
            color: white;
            font-weight: 600;
        }
        .stress-btn:hover {
            background: linear-gradient(135deg, #eba0ac, #b4befe);
        }

        .modal {
            display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0;
            background: rgba(0,0,0,0.7); z-index: 1000; align-items: center; justify-content: center;
        }
        .modal.active { display: flex; }
        .modal-content {
            background: var(--bg-secondary); border: 1px solid var(--border-color);
            border-radius: 12px; width: 90%; max-width: 600px; max-height: 80vh; overflow: hidden;
        }
        .modal-header {
            display: flex; justify-content: space-between; align-items: center;
            padding: 16px 20px; border-bottom: 1px solid var(--border-color);
        }
        .modal-header h3 { font-size: 16px; }
        .modal-close { background: none; border: none; color: var(--text-secondary); cursor: pointer; font-size: 24px; }
        .modal-body { padding: 20px; max-height: 60vh; overflow-y: auto; }

        .form-group { margin-bottom: 16px; }
        .form-group label { display: block; margin-bottom: 6px; font-size: 13px; font-weight: 500; }
        .form-group input, .form-group select, .form-group textarea {
            width: 100%; padding: 10px 12px; background: var(--bg-tertiary);
            border: 1px solid var(--border-color); border-radius: 6px;
            color: var(--text-primary); font-size: 14px;
        }
        .form-group input:focus, .form-group textarea:focus { outline: none; border-color: var(--accent-blue); }
        .form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }

        .logs-container {
            background: var(--bg-primary); border: 1px solid var(--border-color);
            border-radius: 6px; padding: 12px; font-family: monospace; font-size: 11px;
            max-height: 300px; overflow-y: auto; white-space: pre-wrap;
        }

        .job-list { max-height: 200px; overflow-y: auto; }
        .job-item {
            padding: 8px; border-bottom: 1px solid var(--border-color);
            display: flex; justify-content: space-between; align-items: center;
        }
        .job-item:last-child { border-bottom: none; }
        .job-success { color: var(--accent-green); }
        .job-failed { color: var(--accent-red); }

        .detail-grid {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 12px;
            margin-bottom: 20px;
        }
        .detail-item {
            background: var(--bg-tertiary);
            padding: 12px;
            border-radius: 8px;
        }
        .detail-item label {
            font-size: 11px;
            color: var(--text-secondary);
            text-transform: uppercase;
            display: block;
            margin-bottom: 4px;
        }
        .detail-item .value {
            font-size: 16px;
            font-weight: 600;
        }

        .toast {
            position: fixed; bottom: 20px; right: 20px; padding: 12px 20px;
            background: var(--bg-secondary); border: 1px solid var(--border-color);
            border-radius: 8px; z-index: 2000; transform: translateY(100px); opacity: 0; transition: all 0.3s;
        }
        .toast.active { transform: translateY(0); opacity: 1; }
        .toast.success { border-left: 4px solid var(--accent-green); }
        .toast.error { border-left: 4px solid var(--accent-red); }

        .empty-state { text-align: center; padding: 40px; color: var(--text-secondary); }
        .refresh-indicator { display: flex; align-items: center; gap: 6px; color: var(--text-secondary); font-size: 12px; }
        .refresh-indicator .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--accent-green); animation: pulse 2s infinite; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }

        .hint-text {
            font-size: 11px;
            color: var(--text-secondary);
            margin-top: 8px;
            font-style: italic;
        }

        @media (max-width: 1200px) {
            .main-grid { grid-template-columns: 1fr; }
            .stats-grid { grid-template-columns: repeat(3, 1fr); }
        }
        @media (max-width: 768px) {
            .stats-grid { grid-template-columns: repeat(2, 1fr); }
            .detail-grid { grid-template-columns: 1fr 1fr; }
        }
    </style>
</head>
<body>
    <div class="container">
        <header>
            <div class="logo">
                <div class="logo-icon">&#x1F4E6;</div>
                <h1>minic <span>v2.0 Dashboard</span></h1>
            </div>
            <div class="header-actions">
                <div class="refresh-indicator">
                    <span class="dot"></span>
                    <span id="refresh-countdown">3s</span>
                </div>
                <button class="btn" onclick="refreshAll()">&#x21BB; Refresh</button>
                <button class="btn btn-primary" onclick="showModal('create-modal')">+ New Container</button>
            </div>
        </header>

        <div class="stats-grid">
            <div class="stat-card"><h3>Total</h3><div class="value blue" id="stat-total">0</div></div>
            <div class="stat-card"><h3>Running</h3><div class="value green" id="stat-running">0</div></div>
            <div class="stat-card"><h3>Paused</h3><div class="value yellow" id="stat-paused">0</div></div>
            <div class="stat-card"><h3>Stopped</h3><div class="value red" id="stat-stopped">0</div></div>
            <div class="stat-card"><h3>Total Processes</h3><div class="value purple" id="stat-pids">0</div></div>
            <div class="stat-card"><h3>OOM Kills</h3><div class="value orange" id="stat-oom">0</div></div>
        </div>

        <div class="main-grid">
            <div class="panel">
                <div class="panel-header">
                    <h2>Containers</h2>
                    <select id="filter-status" onchange="refreshAll()" style="padding: 4px 8px; background: var(--bg-tertiary); border: 1px solid var(--border-color); border-radius: 4px; color: var(--text-primary); font-size: 12px;">
                        <option value="all">All Status</option>
                        <option value="running">Running</option>
                        <option value="paused">Paused</option>
                        <option value="stopped">Stopped</option>
                    </select>
                </div>
                <table>
                    <thead>
                        <tr>
                            <th>Name</th>
                            <th>Status</th>
                            <th>Memory</th>
                            <th>Processes</th>
                            <th>OOM</th>
                            <th>Actions</th>
                        </tr>
                    </thead>
                    <tbody id="containers-tbody">
                        <tr><td colspan="6"><div class="empty-state">No containers</div></td></tr>
                    </tbody>
                </table>
            </div>

            <div>
                <div class="panel" style="margin-bottom: 16px;">
                    <div class="panel-header">
                        <h2>Resource Monitor</h2>
                        <select id="chart-container" onchange="loadContainerChart()" style="padding: 4px 8px; background: var(--bg-tertiary); border: 1px solid var(--border-color); border-radius: 4px; color: var(--text-primary); font-size: 12px;">
                            <option value="">Select container...</option>
                        </select>
                    </div>
                    <div class="panel-body">
                        <div class="chart-tabs">
                            <div class="chart-tab active" onclick="switchChart('memory')">Memory</div>
                            <div class="chart-tab" onclick="switchChart('cpu')">CPU</div>
                        </div>
                        <div class="chart-container">
                            <canvas id="resourceChart"></canvas>
                        </div>
                    </div>
                </div>

                <div class="panel">
                    <div class="panel-header">
                        <h2>Memory Stress Test</h2>
                    </div>
                    <div class="panel-body">
                        <div class="form-group">
                            <select id="stress-container" style="padding: 10px; background: var(--bg-tertiary); border: 1px solid var(--border-color); border-radius: 6px; color: var(--text-primary); width: 100%;">
                                <option value="">Select container...</option>
                            </select>
                        </div>
                        <div class="form-row" style="margin-bottom: 12px;">
                            <div class="form-group" style="margin-bottom: 0;">
                                <input type="number" id="stress-mb" value="50" min="10" max="1024" placeholder="Memory (MB)">
                            </div>
                            <button class="btn stress-btn" onclick="runMemoryStress()" style="height: 42px;">Allocate Memory</button>
                        </div>
                        <p class="hint-text">Allocate memory to test cgroup limits. If allocation exceeds the container limit, the process will be OOM-killed.</p>
                    </div>
                </div>
            </div>
        </div>

        <!-- Interactive Terminal Panel -->
        <div class="panel terminal-panel">
            <div class="panel-header">
                <h2>Interactive Terminal</h2>
                <div class="terminal-status">
                    <span class="terminal-status-dot" id="terminal-status-dot"></span>
                    <span id="terminal-status-text">Not connected</span>
                </div>
            </div>
            <div class="panel-body">
                <div class="terminal-select-container">
                    <select class="terminal-select" id="terminal-container-select">
                        <option value="">Select a container to connect...</option>
                    </select>
                    <button class="btn btn-primary terminal-connect-btn" onclick="connectTerminal()">Connect</button>
                    <button class="btn" onclick="disconnectTerminal()">Disconnect</button>
                    <button class="btn" onclick="clearTerminal()">Clear</button>
                </div>
                <div class="terminal" id="terminal">
                    <div class="terminal-header">
                        <div class="terminal-buttons">
                            <span class="terminal-btn close"></span>
                            <span class="terminal-btn minimize"></span>
                            <span class="terminal-btn maximize"></span>
                        </div>
                        <div class="terminal-title" id="terminal-title">minic terminal</div>
                    </div>
                    <div class="terminal-body" id="terminal-body" onclick="focusTerminalInput()">
                        <div class="terminal-output" id="terminal-output">
                            <div class="terminal-line info">Welcome to minic interactive terminal</div>
                            <div class="terminal-line info">Select a container and click "Connect" to start</div>
                            <div class="terminal-line"></div>
                            <div class="terminal-line warning">Tip: Try 'stress-mem 50' to allocate 50MB and test memory limits</div>
                            <div class="terminal-line"></div>
                        </div>
                        <div class="terminal-prompt" id="terminal-prompt" style="display: none;">
                            <span class="prompt-user">root</span><span class="prompt-at">@</span><span class="prompt-container" id="prompt-container">container</span><span class="prompt-colon">:</span><span class="prompt-path" id="prompt-path">/</span><span class="prompt-symbol">$</span>
                            <div class="terminal-input-wrapper">
                                <input type="text" class="terminal-input" id="terminal-input" autocomplete="off" spellcheck="false" placeholder="Type a command...">
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <!-- Create Modal -->
    <div class="modal" id="create-modal">
        <div class="modal-content">
            <div class="modal-header">
                <h3>Create Container</h3>
                <button class="modal-close" onclick="hideModal('create-modal')">&times;</button>
            </div>
            <div class="modal-body">
                <form onsubmit="createContainer(event)">
                    <div class="form-group">
                        <label>Name</label>
                        <input type="text" id="create-name" required pattern="[a-zA-Z0-9][a-zA-Z0-9_-]*" placeholder="my-container">
                    </div>
                    <div class="form-row">
                        <div class="form-group">
                            <label>Memory (MB)</label>
                            <input type="number" id="create-mem" value="128" min="32" max="8192">
                        </div>
                        <div class="form-group">
                            <label>CPU (%)</label>
                            <input type="number" id="create-cpu" value="50" min="1" max="100">
                        </div>
                    </div>
                    <div class="form-group">
                        <label>Command</label>
                        <input type="text" id="create-cmd" value="/bin/sh">
                    </div>
                    <button type="submit" class="btn btn-primary" style="width: 100%;">Create</button>
                </form>
            </div>
        </div>
    </div>

    <!-- Details Modal -->
    <div class="modal" id="details-modal">
        <div class="modal-content" style="max-width: 750px;">
            <div class="modal-header">
                <h3>Container: <span id="details-name"></span></h3>
                <button class="modal-close" onclick="hideModal('details-modal')">&times;</button>
            </div>
            <div class="modal-body">
                <div class="detail-grid">
                    <div class="detail-item">
                        <label>Status</label>
                        <div class="value" id="details-status"></div>
                    </div>
                    <div class="detail-item">
                        <label>PID</label>
                        <div class="value" id="details-pid">-</div>
                    </div>
                    <div class="detail-item">
                        <label>Processes</label>
                        <div class="value" id="details-pids">0</div>
                    </div>
                    <div class="detail-item">
                        <label>Memory Usage</label>
                        <div class="value" id="details-mem">N/A</div>
                    </div>
                    <div class="detail-item">
                        <label>Memory Limit</label>
                        <div class="value" id="details-mem-limit">N/A</div>
                    </div>
                    <div class="detail-item">
                        <label>CPU Limit</label>
                        <div class="value" id="details-cpu">N/A</div>
                    </div>
                    <div class="detail-item">
                        <label>OOM Kills</label>
                        <div class="value" id="details-oom">0</div>
                    </div>
                    <div class="detail-item">
                        <label>CPU Time</label>
                        <div class="value" id="details-cpu-time">0s</div>
                    </div>
                    <div class="detail-item">
                        <label>Created</label>
                        <div class="value" id="details-created">-</div>
                    </div>
                </div>
                <h4 style="margin-bottom: 8px;">Logs</h4>
                <div class="logs-container" id="details-logs">Loading...</div>
                <h4 style="margin: 16px 0 8px;">Jobs Executed</h4>
                <div class="job-list" id="details-jobs">No jobs</div>
            </div>
        </div>
    </div>

    <div class="toast" id="toast"></div>

    <script>
        let chart = null;
        let currentChartType = 'memory';
        let refreshTimer = null;
        let countdown = 3;

        // Terminal state
        let terminalConnected = false;
        let terminalContainer = null;
        let terminalCwd = '/';
        let commandHistory = [];
        let historyIndex = -1;

        document.addEventListener('DOMContentLoaded', () => {
            initChart();
            refreshAll();
            startAutoRefresh();
            setupTerminal();
        });

        function startAutoRefresh() {
            countdown = 3;
            refreshTimer = setInterval(() => {
                countdown--;
                document.getElementById('refresh-countdown').textContent = countdown + 's';
                if (countdown <= 0) {
                    refreshAll();
                    countdown = 3;
                }
            }, 1000);
        }

        function initChart() {
            const ctx = document.getElementById('resourceChart').getContext('2d');
            chart = new Chart(ctx, {
                type: 'line',
                data: { labels: [], datasets: [{ label: 'Memory (MB)', data: [], borderColor: '#58a6ff', backgroundColor: 'rgba(88, 166, 255, 0.1)', fill: true, tension: 0.3 }] },
                options: {
                    responsive: true, maintainAspectRatio: false,
                    scales: { y: { beginAtZero: true, grid: { color: '#30363d' }, ticks: { color: '#8b949e' } }, x: { grid: { color: '#30363d' }, ticks: { color: '#8b949e', maxTicksLimit: 8 } } },
                    plugins: { legend: { display: false } }
                }
            });
        }

        async function refreshAll() {
            try {
                const res = await fetch('/api/containers');
                const data = await res.json();
                updateDashboard(data.containers || []);
            } catch (e) { console.error(e); }
        }

        function updateDashboard(containers) {
            const filter = document.getElementById('filter-status').value;
            const filtered = filter === 'all' ? containers : containers.filter(c => c.status === filter);

            const running = containers.filter(c => c.status === 'running').length;
            const paused = containers.filter(c => c.status === 'paused').length;
            const stopped = containers.filter(c => c.status === 'stopped').length;
            let totalPids = 0;
            let totalOom = 0;

            containers.forEach(c => {
                totalPids += c.pids_count || 0;
                totalOom += c.oom_kill_count || 0;
            });

            document.getElementById('stat-total').textContent = containers.length;
            document.getElementById('stat-running').textContent = running;
            document.getElementById('stat-paused').textContent = paused;
            document.getElementById('stat-stopped').textContent = stopped;
            document.getElementById('stat-pids').textContent = totalPids;
            document.getElementById('stat-oom').textContent = totalOom;

            const tbody = document.getElementById('containers-tbody');
            if (filtered.length === 0) {
                tbody.innerHTML = '<tr><td colspan="6"><div class="empty-state">No containers</div></td></tr>';
            } else {
                tbody.innerHTML = filtered.map(c => {
                    const memPercent = c.memory_percent || 0;
                    const memClass = memPercent > 80 ? 'high' : memPercent > 50 ? 'medium' : 'low';
                    const name = c.container_name || c.name;
                    const oomCount = c.oom_kill_count || 0;
                    const pidsCount = c.pids_count || 0;

                    let actions = '';
                    if (c.status === 'running') {
                        actions = `
                            <button class="btn btn-sm btn-warning" onclick="pauseContainer('${name}')">Pause</button>
                            <button class="btn btn-sm btn-danger" onclick="stopContainer('${name}')">Stop</button>
                        `;
                    } else if (c.status === 'paused') {
                        actions = `
                            <button class="btn btn-sm btn-primary" onclick="resumeContainer('${name}')">Resume</button>
                            <button class="btn btn-sm btn-danger" onclick="stopContainer('${name}')">Stop</button>
                        `;
                    } else {
                        actions = `
                            <button class="btn btn-sm btn-primary" onclick="restartContainer('${name}')">Start</button>
                            <button class="btn btn-sm btn-danger" onclick="deleteContainer('${name}')">Delete</button>
                        `;
                    }

                    const statusDotClass = c.status === 'running' ? 'status-dot running' : 'status-dot';

                    return `<tr onclick="showDetails('${name}')" style="cursor:pointer">
                        <td><strong>${name}</strong></td>
                        <td><span class="status-badge ${c.status}"><span class="${statusDotClass}"></span>${c.status}</span></td>
                        <td>
                            <div style="display:flex;flex-direction:column;gap:4px;">
                                <span>${c.memory_usage || 'N/A'} / ${c.memory_limit || 'N/A'}</span>
                                <div class="progress-bar"><div class="fill ${memClass}" style="width:${memPercent}%"></div></div>
                            </div>
                        </td>
                        <td><span class="pids-badge">${pidsCount}</span></td>
                        <td>${oomCount > 0 ? `<span class="oom-badge">${oomCount} kills</span>` : '-'}</td>
                        <td class="actions-cell" onclick="event.stopPropagation()">${actions}<button class="btn btn-sm" onclick="showDetails('${name}')">Info</button></td>
                    </tr>`;
                }).join('');
            }

            // Update dropdowns
            const runningContainers = containers.filter(c => c.status === 'running');
            const chartSelect = document.getElementById('chart-container');
            const terminalSelect = document.getElementById('terminal-container-select');
            const stressSelect = document.getElementById('stress-container');
            const currentChart = chartSelect.value;
            const currentTerminal = terminalSelect.value;
            const currentStress = stressSelect.value;

            chartSelect.innerHTML = '<option value="">Select container...</option>' + containers.map(c => `<option value="${c.container_name}">${c.container_name}</option>`).join('');
            terminalSelect.innerHTML = '<option value="">Select a container to connect...</option>' + runningContainers.map(c => `<option value="${c.container_name}">${c.container_name} (running)</option>`).join('');
            stressSelect.innerHTML = '<option value="">Select container...</option>' + runningContainers.map(c => `<option value="${c.container_name}">${c.container_name}</option>`).join('');

            if (currentChart) chartSelect.value = currentChart;
            if (currentTerminal && runningContainers.find(c => c.container_name === currentTerminal)) {
                terminalSelect.value = currentTerminal;
            }
            if (currentStress && runningContainers.find(c => c.container_name === currentStress)) {
                stressSelect.value = currentStress;
            }

            // Check if terminal container is still running
            if (terminalConnected && terminalContainer) {
                const containerStillRunning = runningContainers.find(c => c.container_name === terminalContainer);
                if (!containerStillRunning) {
                    disconnectTerminal();
                    appendTerminalOutput('Container stopped or no longer running', 'error');
                }
            }
        }

        // ==================== Memory Stress Test ====================

        async function runMemoryStress() {
            const container = document.getElementById('stress-container').value;
            const mb = parseInt(document.getElementById('stress-mb').value);

            if (!container) {
                toast('Please select a container', 'error');
                return;
            }

            if (!mb || mb < 10) {
                toast('Please enter a valid memory amount (min 10MB)', 'error');
                return;
            }

            toast(`Allocating ${mb}MB in ${container}...`, 'success');

            try {
                // Use dd to allocate memory - this will trigger OOM if exceeds limit
                const command = `dd if=/dev/zero bs=1M count=${mb} 2>&1 | head -c ${mb}M > /dev/null; echo "Allocated ${mb}MB"`;

                const res = await fetch(`/api/containers/${container}/exec`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ command })
                });

                const data = await res.json();

                if (data.success) {
                    if (data.stdout) toast(data.stdout.trim(), 'success');
                    if (data.stderr) toast(data.stderr.trim(), 'error');
                } else {
                    toast(`Error: ${data.error}`, 'error');
                }

                // Refresh to see updated stats
                setTimeout(refreshAll, 500);

            } catch (e) {
                toast('Error: ' + e.message, 'error');
            }
        }

        // ==================== Terminal Functions ====================

        function setupTerminal() {
            const input = document.getElementById('terminal-input');
            input.addEventListener('keydown', handleTerminalKeydown);
        }

        function focusTerminalInput() {
            if (terminalConnected) {
                document.getElementById('terminal-input').focus();
            }
        }

        function connectTerminal() {
            const select = document.getElementById('terminal-container-select');
            const containerName = select.value;

            if (!containerName) {
                toast('Please select a container first', 'error');
                return;
            }

            terminalContainer = containerName;
            terminalConnected = true;
            terminalCwd = '/';
            commandHistory = [];
            historyIndex = -1;

            // Update UI
            document.getElementById('terminal-prompt').style.display = 'flex';
            document.getElementById('prompt-container').textContent = containerName;
            document.getElementById('prompt-path').textContent = terminalCwd;
            document.getElementById('terminal-title').textContent = `root@${containerName}:${terminalCwd}`;
            document.getElementById('terminal-status-dot').className = 'terminal-status-dot connected';
            document.getElementById('terminal-status-text').textContent = `Connected to ${containerName}`;

            // Clear and show welcome message
            const output = document.getElementById('terminal-output');
            output.innerHTML = '';
            appendTerminalOutput(`Connected to container: ${containerName}`, 'success');
            appendTerminalOutput(`Type commands to execute inside the container`, 'info');
            appendTerminalOutput('', '');
            appendTerminalOutput(`Commands:`, 'info');
            appendTerminalOutput(`  stress-mem <MB>  - Allocate memory to test limits`, 'output');
            appendTerminalOutput(`  free -m         - Show memory usage`, 'output');
            appendTerminalOutput(`  ps aux          - List processes`, 'output');
            appendTerminalOutput(`  cat /proc/meminfo - Detailed memory info`, 'output');
            appendTerminalOutput('', '');

            focusTerminalInput();
            toast(`Connected to ${containerName}`, 'success');
        }

        function disconnectTerminal() {
            if (terminalConnected) {
                appendTerminalOutput(`Disconnected from ${terminalContainer}`, 'info');
            }

            terminalConnected = false;
            terminalContainer = null;
            terminalCwd = '/';

            document.getElementById('terminal-prompt').style.display = 'none';
            document.getElementById('terminal-title').textContent = 'minic terminal';
            document.getElementById('terminal-status-dot').className = 'terminal-status-dot disconnected';
            document.getElementById('terminal-status-text').textContent = 'Not connected';
        }

        function clearTerminal() {
            document.getElementById('terminal-output').innerHTML = '';
            if (terminalConnected) {
                appendTerminalOutput(`Terminal cleared - Connected to ${terminalContainer}`, 'info');
            } else {
                appendTerminalOutput('Welcome to minic interactive terminal', 'info');
                appendTerminalOutput('Select a container and click "Connect" to start', 'info');
            }
        }

        function appendTerminalOutput(text, type = 'output') {
            const output = document.getElementById('terminal-output');
            const line = document.createElement('div');
            line.className = `terminal-line ${type}`;
            line.textContent = text;
            output.appendChild(line);

            // Auto-scroll to bottom
            const body = document.getElementById('terminal-body');
            body.scrollTop = body.scrollHeight;
        }

        function appendCommandLine(command) {
            const output = document.getElementById('terminal-output');
            const line = document.createElement('div');
            line.className = 'terminal-line command';
            line.innerHTML = `<span style="color:#a6e3a1;font-weight:700">root</span><span style="color:#cdd6f4">@</span><span style="color:#cba6f7;font-weight:700">${terminalContainer}</span><span style="color:#cdd6f4">:</span><span style="color:#89b4fa;font-weight:700">${terminalCwd}</span><span style="color:#f38ba8;font-weight:700">$</span> <span style="color:#cdd6f4">${escapeHtml(command)}</span>`;
            output.appendChild(line);
        }

        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }

        async function handleTerminalKeydown(e) {
            const input = document.getElementById('terminal-input');

            if (e.key === 'Enter') {
                e.preventDefault();
                const command = input.value.trim();
                input.value = '';

                if (command) {
                    commandHistory.push(command);
                    historyIndex = commandHistory.length;
                    await executeTerminalCommand(command);
                }
            } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                if (historyIndex > 0) {
                    historyIndex--;
                    input.value = commandHistory[historyIndex];
                }
            } else if (e.key === 'ArrowDown') {
                e.preventDefault();
                if (historyIndex < commandHistory.length - 1) {
                    historyIndex++;
                    input.value = commandHistory[historyIndex];
                } else {
                    historyIndex = commandHistory.length;
                    input.value = '';
                }
            } else if (e.key === 'c' && e.ctrlKey) {
                e.preventDefault();
                appendCommandLine(input.value + '^C');
                input.value = '';
            } else if (e.key === 'l' && e.ctrlKey) {
                e.preventDefault();
                clearTerminal();
            }
        }

        async function executeTerminalCommand(command) {
            if (!terminalConnected || !terminalContainer) {
                appendTerminalOutput('Not connected to any container', 'error');
                return;
            }

            // Display the command
            appendCommandLine(command);

            // Handle built-in commands
            const parts = command.split(/\s+/);
            const cmd = parts[0];

            // Handle cd command specially
            if (cmd === 'cd') {
                const newPath = parts[1] || '/';
                await handleCdCommand(newPath);
                return;
            }

            // Handle clear
            if (cmd === 'clear') {
                clearTerminal();
                return;
            }

            // Handle stress-mem shortcut
            if (cmd === 'stress-mem') {
                const mb = parseInt(parts[1]) || 50;
                appendTerminalOutput(`Allocating ${mb}MB of memory...`, 'warning');
                command = `dd if=/dev/zero bs=1M count=${mb} 2>/dev/null | cat > /dev/null && echo "Successfully allocated ${mb}MB" || echo "Allocation failed (possibly OOM killed)"`;
            }

            // Execute command in container
            try {
                const fullCommand = terminalCwd === '/'
                    ? command
                    : `cd ${terminalCwd} && ${command}`;

                const res = await fetch(`/api/containers/${terminalContainer}/exec`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ command: fullCommand })
                });

                const data = await res.json();

                if (data.success) {
                    if (data.stdout) {
                        data.stdout.split('\\n').forEach(line => {
                            if (line) appendTerminalOutput(line, 'output');
                        });
                    }
                    if (data.stderr) {
                        data.stderr.split('\\n').forEach(line => {
                            if (line.trim()) appendTerminalOutput(line, 'error');
                        });
                    }
                    if (data.exit_code !== 0 && data.exit_code !== undefined) {
                        appendTerminalOutput(`Exit code: ${data.exit_code}`, 'error');
                    }
                } else {
                    appendTerminalOutput(`Error: ${data.error}`, 'error');
                }
            } catch (e) {
                appendTerminalOutput(`Error: ${e.message}`, 'error');
            }

            // Refresh stats after command
            setTimeout(refreshAll, 500);
        }

        async function handleCdCommand(path) {
            let newPath;

            if (path === '~' || path === '') {
                newPath = '/root';
            } else if (path === '-') {
                newPath = terminalCwd;
            } else if (path.startsWith('/')) {
                newPath = path;
            } else if (path === '..') {
                const parts = terminalCwd.split('/').filter(p => p);
                parts.pop();
                newPath = '/' + parts.join('/');
                if (!newPath || newPath === '/') newPath = '/';
            } else {
                newPath = terminalCwd === '/' ? `/${path}` : `${terminalCwd}/${path}`;
            }

            // Normalize path
            newPath = newPath.replace(/\/+/g, '/').replace(/\/$/, '') || '/';

            // Verify the directory exists
            try {
                const res = await fetch(`/api/containers/${terminalContainer}/exec`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ command: `test -d "${newPath}" && echo "OK" || echo "FAIL"` })
                });

                const data = await res.json();

                if (data.success && data.stdout && data.stdout.trim() === 'OK') {
                    terminalCwd = newPath;
                    document.getElementById('prompt-path').textContent = terminalCwd;
                    document.getElementById('terminal-title').textContent = `root@${terminalContainer}:${terminalCwd}`;
                } else {
                    appendTerminalOutput(`cd: ${path}: No such file or directory`, 'error');
                }
            } catch (e) {
                appendTerminalOutput(`Error: ${e.message}`, 'error');
            }
        }

        // ==================== Chart Functions ====================

        function switchChart(type) {
            currentChartType = type;
            document.querySelectorAll('.chart-tab').forEach(t => t.classList.remove('active'));
            event.target.classList.add('active');
            loadContainerChart();
        }

        async function loadContainerChart() {
            const name = document.getElementById('chart-container').value;
            if (!name) {
                chart.data.labels = [];
                chart.data.datasets[0].data = [];
                chart.update();
                return;
            }

            try {
                const res = await fetch(`/api/containers/${name}/stats?limit=50`);
                const data = await res.json();
                const history = data.history || [];

                const labels = history.map(h => new Date(h.timestamp).toLocaleTimeString());
                let values, label, color;

                if (currentChartType === 'memory') {
                    values = history.map(h => (h.memory_usage_bytes || 0) / (1024 * 1024));
                    label = 'Memory (MB)';
                    color = '#58a6ff';
                } else {
                    values = history.map(h => (h.cpu_usage_usec || 0) / 1000000);
                    label = 'CPU Time (s)';
                    color = '#3fb950';
                }

                chart.data.labels = labels;
                chart.data.datasets[0].data = values;
                chart.data.datasets[0].label = label;
                chart.data.datasets[0].borderColor = color;
                chart.data.datasets[0].backgroundColor = color + '20';
                chart.update();
            } catch (e) { console.error(e); }
        }

        // ==================== Container Actions ====================

        async function showDetails(name) {
            document.getElementById('details-name').textContent = name;
            showModal('details-modal');

            try {
                const [containerRes, logsRes, jobsRes] = await Promise.all([
                    fetch(`/api/containers/${name}`),
                    fetch(`/api/containers/${name}/logs?tail=50`),
                    fetch(`/api/containers/${name}/jobs`)
                ]);

                const container = (await containerRes.json()).container;
                const logs = (await logsRes.json()).logs;
                const jobs = (await jobsRes.json()).jobs || [];

                document.getElementById('details-status').innerHTML = `<span class="status-badge ${container.status}"><span class="status-dot"></span>${container.status}</span>`;
                document.getElementById('details-pid').textContent = container.pid || '-';
                document.getElementById('details-pids').textContent = container.pids_count || 0;
                document.getElementById('details-mem').textContent = container.memory_usage || 'N/A';
                document.getElementById('details-mem-limit').textContent = container.memory_limit || 'N/A';
                document.getElementById('details-cpu').textContent = container.cpu_limit || 'N/A';
                document.getElementById('details-oom').textContent = container.oom_kill_count || 0;
                document.getElementById('details-cpu-time').textContent = container.cpu_usage || '0s';
                document.getElementById('details-created').textContent = container.creation_time ? new Date(container.creation_time).toLocaleString() : '-';
                document.getElementById('details-logs').textContent = logs || 'No logs';

                if (jobs.length === 0) {
                    document.getElementById('details-jobs').innerHTML = '<div class="empty-state">No jobs executed</div>';
                } else {
                    document.getElementById('details-jobs').innerHTML = jobs.slice(-10).reverse().map(j => `
                        <div class="job-item">
                            <span>${j.job_name}: <code>${j.command.substring(0,30)}${j.command.length > 30 ? '...' : ''}</code></span>
                            <span class="${j.success ? 'job-success' : 'job-failed'}">${j.success ? 'OK' : 'FAIL'} (${j.duration_ms?.toFixed(0)}ms)</span>
                        </div>
                    `).join('');
                }
            } catch (e) { console.error(e); }
        }

        async function createContainer(e) {
            e.preventDefault();
            const name = document.getElementById('create-name').value;
            const mem = parseInt(document.getElementById('create-mem').value);
            const cpu = parseInt(document.getElementById('create-cpu').value);
            const cmd = document.getElementById('create-cmd').value;

            try {
                const res = await fetch('/api/containers', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ name, memory_limit: mem, cpu_limit: cpu, command: cmd })
                });
                const data = await res.json();
                if (data.success) {
                    toast('Container created', 'success');
                    hideModal('create-modal');
                    document.getElementById('create-name').value = '';
                    refreshAll();
                } else {
                    toast(data.error, 'error');
                }
            } catch (e) { toast('Error: ' + e.message, 'error'); }
        }

        async function pauseContainer(name) {
            try {
                const res = await fetch(`/api/containers/${name}/pause`, { method: 'POST' });
                const data = await res.json();
                toast(data.success ? 'Container paused' : data.error, data.success ? 'success' : 'error');
                refreshAll();
            } catch (e) { toast('Error: ' + e.message, 'error'); }
        }

        async function resumeContainer(name) {
            try {
                const res = await fetch(`/api/containers/${name}/resume`, { method: 'POST' });
                const data = await res.json();
                toast(data.success ? 'Container resumed' : data.error, data.success ? 'success' : 'error');
                refreshAll();
            } catch (e) { toast('Error: ' + e.message, 'error'); }
        }

        async function stopContainer(name) {
            if (!confirm(`Stop "${name}"?`)) return;
            try {
                const res = await fetch(`/api/containers/${name}/stop`, { method: 'POST' });
                const data = await res.json();
                toast(data.success ? 'Container stopped' : data.error, data.success ? 'success' : 'error');
                refreshAll();
            } catch (e) { toast('Error: ' + e.message, 'error'); }
        }

        async function restartContainer(name) {
            try {
                const res = await fetch(`/api/containers/${name}/restart`, { method: 'POST' });
                const data = await res.json();
                toast(data.success ? 'Container started' : data.error, data.success ? 'success' : 'error');
                refreshAll();
            } catch (e) { toast('Error: ' + e.message, 'error'); }
        }

        async function deleteContainer(name) {
            if (!confirm(`Permanently delete "${name}"?`)) return;
            try {
                const res = await fetch(`/api/containers/${name}`, { method: 'DELETE' });
                const data = await res.json();
                toast(data.success ? 'Container deleted' : data.error, data.success ? 'success' : 'error');
                refreshAll();
            } catch (e) { toast('Error: ' + e.message, 'error'); }
        }

        // ==================== Utility Functions ====================

        function showModal(id) { document.getElementById(id).classList.add('active'); }
        function hideModal(id) { document.getElementById(id).classList.remove('active'); }

        function toast(msg, type) {
            const t = document.getElementById('toast');
            t.textContent = msg;
            t.className = `toast ${type} active`;
            setTimeout(() => t.classList.remove('active'), 3000);
        }

        document.querySelectorAll('.modal').forEach(m => m.addEventListener('click', e => { if (e.target === m) m.classList.remove('active'); }));
        document.addEventListener('keydown', e => { if (e.key === 'Escape') document.querySelectorAll('.modal.active').forEach(m => m.classList.remove('active')); });
    </script>
</body>
</html>
'''

@app.route('/')
def dashboard():
    return render_template_string(DASHBOARD_HTML)

@app.route('/api/containers', methods=['GET'])
def list_containers():
    try:
        return jsonify({"success": True, "containers": state_manager.list_containers()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers', methods=['POST'])
def create_container():
    try:
        data = request.get_json()
        container = Container(
            name=data.get('name'),
            command=data.get('command', '/bin/sh'),
            memory_limit=data.get('memory_limit', 512),
            cpu_limit=data.get('cpu_limit', 50)
        )
        container.run()
        return jsonify({"success": True, "pid": container.pid})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>', methods=['GET'])
def get_container(name):
    try:
        data = state_manager.load_container(name)
        return jsonify({"success": True, "container": state_manager._enrich_container_data(data)})
    except FileNotFoundError:
        return jsonify({"success": False, "error": "Not found"}), 404
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>', methods=['DELETE'])
def delete_container(name):
    try:
        Container.load(name).delete()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>/stop', methods=['POST'])
def stop_container(name):
    try:
        Container.load(name).stop()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>/pause', methods=['POST'])
def pause_container(name):
    try:
        Container.load(name).pause()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>/resume', methods=['POST'])
def resume_container(name):
    try:
        Container.load(name).resume()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>/restart', methods=['POST'])
def restart_container(name):
    try:
        container = Container.load(name)
        container.run()  # Will restart if stopped
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>/logs', methods=['GET'])
def get_logs(name):
    try:
        tail = request.args.get('tail', 100, type=int)
        return jsonify({"success": True, "logs": Container.load(name).logs(tail=tail)})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>/stats', methods=['GET'])
def get_stats(name):
    try:
        limit = request.args.get('limit', 50, type=int)
        return jsonify({"success": True, "history": Container.load(name).get_stats_history(limit)})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>/jobs', methods=['GET'])
def get_jobs(name):
    try:
        return jsonify({"success": True, "jobs": Container.load(name).get_jobs()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>/job', methods=['POST'])
def run_job(name):
    try:
        data = request.get_json()
        result = Container.load(name).exec_job(data.get('command'), data.get('name'))
        return jsonify({"success": True, "job": result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/containers/<name>/exec', methods=['POST'])
def exec_command(name):
    """Execute a command in a container and return output"""
    try:
        data = request.get_json()
        command = data.get('command', '')

        container = Container.load(name)
        state = state_manager.load_container(name)

        if state.get('status') != 'running':
            return jsonify({
                "success": False,
                "error": f"Container is {state.get('status')}, not running"
            }), 400

        result = container.exec(command)

        return jsonify({
            "success": True,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.returncode
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

def main():
    if not check_root():
        print("Error: Must run as root (sudo)")
        sys.exit(1)

    print("=" * 50)
    print("minic Web Dashboard v2.0")
    print("=" * 50)
    print("\nStarting at http://localhost:8080")
    print("Press Ctrl+C to stop\n")

    start_stats_collector()
    app.run(host='0.0.0.0', port=8080, debug=False, threaded=True)

if __name__ == '__main__':
    main()
