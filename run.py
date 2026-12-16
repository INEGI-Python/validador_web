from threading import Thread
from app import create_app
import tkinter
from engine.topologias import fecha,log
from werkzeug.serving import make_server
import os
import subprocess

app = create_app()

def main():
    path = os.path.dirname(os.path.abspath(__file__))
    host = "127.0.0.1"
    port = 5000
    chrome=["start","Chrome","--app",f"--app=http://{host}:{port}","--user-data-dir=%TEMP%","--window-size=1250,1000"]
    edge=["start","msedge","--app",f"--app=http://{host}:{port}","--user-data-dir=%TEMP%","--window-size=1250,1000"]
    
    try:
        server = make_server(host, port, app)
        server_thread = Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
    except Exception as e:
        log(f"Ocurrio un error al intentar levantar el servidor web: {e} ")
        stop_server()
        exit(code=500)

    print(f"Servidor ejecutandose en http://{host}:{port}")

    window = tkinter.Tk()
    window.title("Validador Topológico - Servidor en ejecución")
    window.geometry("100x200")
    window.update_idletasks()
    x = window.winfo_screenwidth() - window.winfo_width()
    y = window.winfo_screenheight() - window.winfo_height() -10
    window.geometry(f"+{x}+{y}")
    window.resizable(False, False)
    icono = os.path.join(path, "app\\static\\img\\logoINEGI.png")
    window.iconphoto(True, tkinter.PhotoImage(file=icono))
    window.configure(bg="#FFFFFF")
    cursor = tkinter._Cursor="hand2"
    img_chrome = tkinter.PhotoImage(file=os.path.join(path, "app\\static\\img\\chrome.png")).subsample(7, 7)
    img_edge = tkinter.PhotoImage(file=os.path.join(path, "app\\static\\img\\edge.png")).subsample(7, 7)
    img_on=tkinter.PhotoImage(file=os.path.join(path, "app\\static\\img\\on.png")).subsample(5, 5)
    img_off=tkinter.PhotoImage(file=os.path.join(path, "app\\static\\img\\off.png")).subsample(5, 5)

    open_button = tkinter.Button(
        window,
        text="Abrir página principal",
        image=img_chrome,
        background="#FFFFFF",
        borderwidth=0,
        cursor=cursor,
        command=lambda: subprocess.run(chrome, shell=True),
    )
    #open_button.setvar("image",img_chrome)
    open_button.pack(side="top",padx=2,pady=5)
    open_button2 = tkinter.Button(
            window,
            text="Abrir página principal",
            image=img_edge,
            background="#FFFFFF",
            borderwidth=0,
            cursor=cursor,
            command=lambda: subprocess.run(edge, shell=True),
        )
   # open_button2.image = img_edge
    open_button2.pack(side="top",padx=2,pady=10)



    def stop_server():
        if server_thread.is_alive():
            server.shutdown()
            server.server_close()
            status.set("Deteniendo...")
            open_button.config(state="disabled")
            open_button2.config(state="disabled")
            stop_button.config(state="disabled",image=img_off)
            etiqueta.config(foreground="#FF0000")
        window.after(1000, window.destroy)


    
    stop_button = tkinter.Button(
        window, text="Detener servidor",image=img_on, background="#FFFFFF", borderwidth=0, command=stop_server
    )
    stop_button.config(cursor=cursor)
    stop_button.pack(side="top", pady=4)
    status = tkinter.StringVar(value="En ejecución")
    etiqueta = tkinter.Label(window, textvariable=status, background="#FFFFFF", justify="center", font=( "Century Gothic", 8, "bold",), foreground="#074B0A")
    etiqueta.pack(pady=5, padx=1)
    window.getvar("tk_strictMotif")  # Evita que se cierre la ventana con Alt+F4
    window.bind("<Alt-F4>", lambda event: None)  # Evita que se cierre la ventana con Alt+F4
    window.bind("<Alt-e>", lambda event: subprocess.run(edge, shell=True))
    window.bind("<Alt-c>", lambda event: subprocess.run(chrome, shell=True))
    window.winfo_toplevel()
    window.attributes("-topmost", True)
    window.attributes("-toolwindow",True)
    window.attributes("-alpha", 0.99)
    
    window.protocol("WM_DELETE_WINDOW", stop_server)
    window.bind("<FocusOut>", lambda event: window.attributes("-alpha", 0.21))
    window.bind("<FocusIn>",lambda event: window.attributes("-alpha", 0.99))
    
    window.mainloop()

if __name__ == "__main__":
    main()

