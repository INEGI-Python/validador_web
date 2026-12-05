from threading import Thread
from app import create_app
import tkinter
import webbrowser
from werkzeug.serving import make_server
import os
import subprocess

app = create_app()

def main():
    path = os.path.dirname(os.path.abspath(__file__))
    host = "127.0.0.1"
    port = 5000
    chrome=["start","Chrome","--app",f"--app=http://{host}:{port}","--user-data-dir=%TEMP%","--window-size=1250,950"]
    edge=["start","msedge","--app",f"--app=http://{host}:{port}","--user-data-dir=%TEMP%","--window-size=1250,950"]
    server = make_server(host, port, app)
    server_thread = Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    window = tkinter.Tk()
    window.title("Validador Topológico - Servidor en ejecución")
    window.geometry("300x200")
    window.resizable(False, False)

    status = tkinter.StringVar(value=f"Servidor en ejecución\n{chrome[3]}")
    tkinter.Label(window, textvariable=status, justify="center").pack(pady=12)
    img_chrome = tkinter.PhotoImage(file=os.path.join(path, "app\\static\\img\\chrome.png")).subsample(5, 5)
    img_edge = tkinter.PhotoImage(file=os.path.join(path, "app\\static\\img\\edge.png")).subsample(5, 5)
    open_button = tkinter.Button(
        window,
        text="Abrir página principal",
        image=img_chrome,
        command=lambda: subprocess.run(chrome, shell=True),
    )
    open_button.image = img_chrome
    open_button.pack(side="left",padx=20, pady=3)
    open_button2 = tkinter.Button(
            window,
            text="Abrir página principal",
            image=img_edge,
            command=lambda: subprocess.run(edge, shell=True),
        )
    open_button2.image = img_edge
    open_button2.pack(side="right",padx=20, pady=3)



    def stop_server():
        if server_thread.is_alive():
            server.shutdown()
            server.server_close()
            status.set("Servidor detenido")
            open_button.config(state="disabled")
            open_button2.config(state="disabled")
            stop_button.config(state="disabled")
        window.after(500, window.destroy)

    stop_button = tkinter.Button(
        window, text="Detener servidor", command=stop_server
    )
    stop_button.pack(fill="x", padx=20, pady=3)
    window.protocol("WM_DELETE_WINDOW", stop_server)
    window.mainloop()

if __name__ == "__main__":
    main()

