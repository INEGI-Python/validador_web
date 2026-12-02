from threading import Timer
from app import create_app
import subprocess

app = create_app()

def main():
    host = "127.0.0.1"
    port = 5000
    chrome=["start","Chrome","--app",f"--app=http://{host}:{port}"]
    edge=["start","msedge","--app",f"--app=http://{host}:{port}"]
    try:
        subprocess.call(args=chrome,shell=True) 
    except Exception as ex:
        subprocess.call(args=edge,shell=True)
      
    try:
        from waitress import serve
        serve(app, host=host, port=port, threads=4)
    except ImportError as ie:
        print(ie)
        app.run(host=host, port=port, debug=False, use_reloader=False, threaded=4)

if __name__ == "__main__":
    main()

