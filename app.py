from flask import Flask, request
from cryptography.fernet import Fernet
import random
import copy
import os
import settings

# Serve files in static/ at the site root (/style.css, /reveal.html).
app = Flask(__name__, static_folder="static", static_url_path="")


@app.route("/")
def index():
    return app.send_static_file("index.html")



@app.route("/assign-secret-santa")
def assign_secret_santa():
    participants = request.args.getlist('p')
    assignees = copy.deepcopy(participants)
    
    while True:
        random.shuffle(assignees)
        assignments = dict(zip(participants, assignees))
        response = "Assignment Links:<br>"
        if all(p != a for p, a in assignments.items()):
            break
    
    for p, a in assignments.items():
        key = Fernet.generate_key()
        encrypted_assignee = Fernet(key).encrypt(a.encode()).decode()
        response += f"<a href='reveal?participant={p}&data={encrypted_assignee}&key={key.decode()}'> {p}'s assignment</a> <br>"
        response += f"unique hash: {key.decode()}<br><br>"
        
    return response

@app.route("/reveal")
def reveal_assignee():
    hash = request.args.get('data')
    key = request.args.get('key')
    fernet = Fernet(key.encode())
    assignee = fernet.decrypt(hash.encode()).decode()
    return f"Your Secret Santa assignment is: {assignee}"

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)