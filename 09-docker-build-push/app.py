from flask import Flask, jsonify
import os

app = Flask(__name__)

@app.route("/")
def hello():
    return jsonify({
        "message": "Hello from K8s",
        "env": os.environ.get("APP_ENV", "unknown"),
        "version": os.environ.get("APP_VERSION", "1.0")
    })

@app.route("/health/ready")
def ready():
    return jsonify({"status": "ready"}), 200

@app.route("/health/live")
def live():
    return jsonify({"status": "alive"}), 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8081)
