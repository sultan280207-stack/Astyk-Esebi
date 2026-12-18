import hashlib
import hmac
import json
import sqlite3
import time
from datetime import date
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
import threading

ROOT = Path(__file__).resolve().parent
DB = ROOT / "grain.db"
ALGORITHMS = ("md5", "sha256", "sha512")

def connect():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def payload(row):
    return json.dumps({key: row[key] for key in ("id", "grain", "weight", "humidity", "supplier", "received")}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")

def hashes(row):
    return {name: hashlib.new(name, payload(row)).hexdigest() for name in ALGORITHMS}

def init():
    with connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS grain (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                grain TEXT NOT NULL, weight REAL NOT NULL, humidity REAL NOT NULL,
                supplier TEXT NOT NULL, received TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS integrity (
                grain_id INTEGER PRIMARY KEY, md5 TEXT NOT NULL,
                sha256 TEXT NOT NULL, sha512 TEXT NOT NULL
            );
        """)

def validate_record(data):
    grain, supplier = str(data["grain"]).strip(), str(data["supplier"]).strip()
    weight, humidity = float(data["weight"]), float(data["humidity"])
    received = date.fromisoformat(data["received"]).isoformat()
    if not grain or not supplier or len(grain) > 80 or len(supplier) > 120:
        raise ValueError("Астық түрі мен жеткізушіні дұрыс енгізіңіз.")
    if not (0 < weight <= 100000 and 0 <= humidity <= 100):
        raise ValueError("Салмақ пен ылғалдылық шектен тыс.")
    return grain, weight, humidity, supplier, received

def add_record(data):
    values = validate_record(data)
    with connect() as conn:
        cursor = conn.execute("INSERT INTO grain(grain,weight,humidity,supplier,received) VALUES (?,?,?,?,?)", values)
        row = conn.execute("SELECT * FROM grain WHERE id=?", (cursor.lastrowid,)).fetchone()
        digest = hashes(row)
        conn.execute("INSERT INTO integrity VALUES (?,?,?,?)", (row["id"], *(digest[n] for n in ALGORITHMS)))
        return row["id"]

def update_record(record_id, data):
    """Рұқсат етілген түзету: дерек пен хэштер бір транзакцияда жаңартылады."""
    values = validate_record(data)
    with connect() as conn:
        cursor = conn.execute("UPDATE grain SET grain=?,weight=?,humidity=?,supplier=?,received=? WHERE id=?", (*values, record_id))
        if cursor.rowcount != 1:
            raise ValueError("Жазба табылмады.")
        row = conn.execute("SELECT * FROM grain WHERE id=?", (record_id,)).fetchone()
        digest = hashes(row)
        conn.execute("INSERT OR REPLACE INTO integrity VALUES (?,?,?,?)", (record_id, *(digest[n] for n in ALGORITHMS)))

def delete_record(record_id):
    """Таңдалған партия мен оның бақылау хэштерін жою."""
    with connect() as conn:
        cursor = conn.execute("DELETE FROM grain WHERE id=?", (record_id,))
        if cursor.rowcount != 1:
            raise ValueError("Жазба табылмады.")
        conn.execute("DELETE FROM integrity WHERE grain_id=?", (record_id,))

def records():
    with connect() as conn:
        rows = conn.execute("SELECT g.*, i.md5, i.sha256, i.sha512 FROM grain g LEFT JOIN integrity i ON g.id=i.grain_id ORDER BY g.id DESC").fetchall()
    output = []
    for row in rows:
        now = hashes(row)
        expected = {a: row[a] for a in ALGORITHMS}
        checks = {a: expected[a] is not None and hmac.compare_digest(expected[a], now[a]) for a in ALGORITHMS}
        output.append({**{k: row[k] for k in ("id", "grain", "weight", "humidity", "supplier", "received")}, "expected": expected, "actual": now, "checks": checks, "ok": all(checks.values())})
    return output

def demo_change(record_id):
    with connect() as conn:
        cursor = conn.execute("UPDATE grain SET weight=weight+1 WHERE id=?", (record_id,))
        if cursor.rowcount != 1:
            raise ValueError("Жазба табылмады.")

def compare(record_id):
    with connect() as conn:
        row = conn.execute("SELECT * FROM grain WHERE id=?", (record_id,)).fetchone()
    if row is None:
        raise ValueError("Жазба табылмады.")
    data = payload(row)
    count = 20000
    results = []
    for name in ALGORITHMS:
        # Median of five independent runs on identical bytes.
        times = []
        for _ in range(5):
            start = time.perf_counter_ns()
            for i in range(count):
                hashlib.new(name, data).digest()
            times.append((time.perf_counter_ns()-start)/1e6)
        median = sorted(times)[2]
        digest = hashlib.new(name, data).digest()
        results.append({"algorithm": name, "bits": len(digest)*8, "ms": round(median,3), "us": round(median*1000/count,3), "count": count, "bytes": len(data)})
    return results

# Интерфейс: барлық мәтін қазақ тілінде.
class AstykApp:
    def __init__(self, root):
        self.root = root
        root.title("Астық есебі — элеватор")
        root.geometry("1080x760")
        root.minsize(780, 600)
        root.configure(bg="#f1f5ed")
        self.style = ttk.Style()
        self.style.theme_use("clam")
        self.style.configure("TFrame", background="#f1f5ed")
        self.style.configure("TLabel", background="#f1f5ed", foreground="#213b2a", font=("Arial",11))
        self.style.configure("TButton", padding=9, font=("Arial",10))
        self.style.configure("Green.TButton", background="#276145", foreground="white")
        self.style.map("Green.TButton", background=[("active","#378357")])
        self.style.configure("Treeview", rowheight=31, font=("Arial",10))
        self.style.configure("Treeview.Heading", background="#dce9d9", font=("Arial",10,"bold"))
        top = tk.Frame(root,bg="#234b35",padx=24,pady=18)
        top.pack(fill="x")
        tk.Label(top,text="АСТЫҚ ЕСЕБІ",bg="#234b35",fg="white",font=("Arial",23,"bold")).pack(anchor="w")
        tk.Label(top,text="Элеватор • деректер тұтастығын бақылау",bg="#234b35",fg="#d4e7d4",font=("Arial",11)).pack(anchor="w")
        body=ttk.Frame(root,padding=16); body.pack(fill="both",expand=True)
        self.stats=ttk.Label(body,font=("Arial",13,"bold")); self.stats.pack(anchor="w",pady=(0,12))
        self.tabs=ttk.Notebook(body); self.tabs.pack(fill="both",expand=True)
        self.registry=ttk.Frame(self.tabs,padding=12); self.security=ttk.Frame(self.tabs,padding=12); self.speed=ttk.Frame(self.tabs,padding=12)
        self.tabs.add(self.registry,text="Астық тізілімі")
        self.tabs.add(self.security,text="Тұтастықты тексеру")
        self.tabs.add(self.speed,text="Алгоритмдерді салыстыру")
        form=ttk.LabelFrame(self.registry,text="Жаңа партия",padding=12); form.pack(fill="x")
        fields=[("grain","Астық түрі"),("supplier","Жеткізуші"),("weight","Салмақ (т)"),("humidity","Ылғалдылық (%)"),("received","Қабылдау күні")]
        self.inputs={}
        for col,(key,label) in enumerate(fields):
            form.columnconfigure(col,weight=1)
            ttk.Label(form,text=label).grid(row=0,column=col,padx=4,sticky="w")
            var=tk.StringVar(); self.inputs[key]=var
            if key=="grain":
                entry=ttk.Combobox(form,textvariable=var,values=["Бидай","Арпа","Сұлы","Жүгері","Тары","Қара бидай"],state="readonly",width=12); var.set("Бидай")
            else:
                entry=ttk.Entry(form,textvariable=var,width=15)
            entry.grid(row=1,column=col,padx=4,pady=6,sticky="ew")
        self.inputs["received"].set(date.today().isoformat())
        ttk.Button(form,text="Партияны сақтау",style="Green.TButton",command=self.save).grid(row=2,column=0,columnspan=5,sticky="ew",pady=6)
        tools=ttk.Frame(self.registry);tools.pack(fill="x",pady=10)
        ttk.Label(tools,text="Іздеу:").pack(side="left")
        self.query=tk.StringVar(); ttk.Entry(tools,textvariable=self.query,width=28).pack(side="left",padx=8)
        self.query.trace_add("write",lambda *_:self.refresh())
        ttk.Button(tools,text="Барлығын тексеру",command=self.refresh).pack(side="right")
        ttk.Button(tools,text="Үлгі дерек қосу",command=self.sample).pack(side="right",padx=6)
        editbar=ttk.Frame(self.registry);editbar.pack(fill="x",pady=(0,8))
        self.edit_btn=ttk.Button(editbar,text="Өңдеу",command=self.edit,state="disabled")
        self.edit_btn.pack(side="left",padx=(0,6))
        self.delete_btn=ttk.Button(editbar,text="Жою",command=self.delete,state="disabled")
        self.delete_btn.pack(side="left")
        table=ttk.Frame(self.registry);table.pack(fill="both",expand=True)
        cols=("id","grain","weight","humidity","supplier","received","status")
        self.tree=ttk.Treeview(table,columns=cols,show="headings",selectmode="browse")
        for key,title,width in zip(cols,["№","Астық","Салмақ, т","Ылғал, %","Жеткізуші","Күні","Тұтастық"],[42,100,85,85,160,110,130]):
            self.tree.heading(key,text=title);self.tree.column(key,width=width,minwidth=40)
        scroll=ttk.Scrollbar(table,orient="vertical",command=self.tree.yview);self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
        self.tree.tag_configure("ok",foreground="#25613c");self.tree.tag_configure("bad",foreground="#b33228")
        self.tree.bind("<<TreeviewSelect>>",self.select)
        self.tree.bind("<Double-1>",lambda _:self.tabs.select(self.security))
        self.selected=None
        self.check_title=ttk.Label(self.security,text="Тізілімнен партияны таңдаңыз.",font=("Arial",14,"bold"));self.check_title.pack(anchor="w")
        self.check_text=tk.Text(self.security,wrap="char",height=17,font=("Consolas",11),bg="white",fg="#234b35",padx=12,pady=10)
        self.check_text.pack(fill="both",expand=True,pady=12);self.check_text.configure(state="disabled")
        ttk.Button(self.security,text="Сынақ: салмақты +1 т өзгерту (хэш өзгермейді)",command=self.tamper).pack(anchor="w")
        ttk.Label(self.security,text="Тек оқу жазбаларында қолданыңыз. Хэш пен дерек қатар ауыстырылса, тексеру жеткіліксіз.",wraplength=800).pack(anchor="w",pady=8)
        ttk.Label(self.speed,text="MD5, SHA-256 және SHA-512",font=("Arial",16,"bold")).pack(anchor="w")
        ttk.Label(self.speed,text="Бірдей дерек • 20 000 есептеу • 5 өлшемнің медианасы").pack(anchor="w",pady=8)
        self.run_btn=ttk.Button(self.speed,text="Өнімділікті өлшеу",style="Green.TButton",command=self.benchmark);self.run_btn.pack(anchor="w")
        self.chart=tk.Canvas(self.speed,bg="white",height=260,highlightthickness=0);self.chart.pack(fill="both",expand=True,pady=12)
        self.result=None
        self.chart.bind("<Configure>",lambda _:self.draw())
        ttk.Label(self.speed,text="MD5 — коллизияларға төзімсіз. SHA-256 және SHA-512 — заманауи алгоритмдер. Нақты жүйеде қорғалған HMAC немесе цифрлық қолтаңба қажет.",wraplength=780).pack(anchor="w")
        self.refresh()

    def save(self):
        try:
            self.selected=add_record({k:v.get() for k,v in self.inputs.items()})
            for k in ("supplier","weight","humidity"): self.inputs[k].set("")
            self.refresh(); messagebox.showinfo("Сақталды","Партия сақталды. Үш бақылау хэші есептелді.")
        except (ValueError,KeyError,TypeError) as e: messagebox.showerror("Қате","Деректерді тексеріңіз: "+str(e))

    def sample(self):
        self.selected=add_record(dict(grain="Бидай",supplier="Үлгі шаруашылық",weight=25.5,humidity=12,received=date.today().isoformat()))
        self.refresh()

    def refresh(self):
        data=records(); self.data={r["id"]:r for r in data}
        self.stats.configure(text=f"Партиялар: {len(data)}     Жалпы салмақ: {sum(r['weight'] for r in data):.2f} т     Сәйкес: {sum(r['ok'] for r in data)}     Өзгерген: {sum(not r['ok'] for r in data)}")
        self.tree.delete(*self.tree.get_children())
        query=self.query.get().casefold().strip()
        for r in data:
            if query and query not in (str(r["id"])+" "+r["grain"]+" "+r["supplier"]).casefold(): continue
            self.tree.insert("","end",iid=str(r["id"]),values=(r["id"],r["grain"],r["weight"],r["humidity"],r["supplier"],r["received"],"Сақталған" if r["ok"] else "Бұзылған"),tags=("ok" if r["ok"] else "bad",))
        if self.selected is not None and self.tree.exists(str(self.selected)):
            self.tree.selection_set(str(self.selected)); self.show_hashes()
        else:
            self.selected=None
            self.show_hashes()

    def select(self,_=None):
        if self.tree.selection():
            self.selected=int(self.tree.selection()[0]);self.show_hashes()
        else:
            self.selected=None; self.show_hashes()

    def edit(self):
        r=self.data.get(self.selected)
        if not r:return
        chosen=r["id"]
        dialog=tk.Toplevel(self.root)
        dialog.title("Партияны өңдеу")
        dialog.transient(self.root)
        dialog.resizable(False,False)
        dialog.grab_set()
        panel=ttk.Frame(dialog,padding=20);panel.pack(fill="both",expand=True)
        ttk.Label(panel,text=f"№{chosen} партиясын өңдеу",font=("Arial",14,"bold")).pack(anchor="w",pady=(0,12))
        variables={}
        for key,label in (("grain","Астық түрі"),("supplier","Жеткізуші"),("weight","Салмақ (т)"),("humidity","Ылғалдылық (%)"),("received","Қабылдау күні (ЖЖЖЖ-АА-КК)")):
            ttk.Label(panel,text=label).pack(anchor="w")
            var=tk.StringVar(value=str(r[key]));variables[key]=var
            if key=="grain":
                widget=ttk.Combobox(panel,textvariable=var,values=["Бидай","Арпа","Сұлы","Жүгері","Тары","Қара бидай"],state="readonly",width=32)
            else:widget=ttk.Entry(panel,textvariable=var,width=35)
            widget.pack(fill="x",pady=(3,9))
        ttk.Label(panel,text="Сақтау кезінде үш бақылау хэші қайта есептеледі.",wraplength=310).pack(anchor="w",pady=6)
        def submit():
            if not messagebox.askyesno("Растау","Өзгерістерді сақтап, бақылау хэштерін жаңарту керек пе?",parent=dialog):return
            try:
                update_record(chosen,{k:v.get() for k,v in variables.items()})
            except (ValueError,KeyError,TypeError,sqlite3.Error) as error:
                messagebox.showerror("Қате",str(error),parent=dialog);return
            dialog.destroy()
            self.selected=chosen;self.result=None;self.draw();self.refresh()
        buttons=ttk.Frame(panel);buttons.pack(fill="x",pady=(8,0))
        ttk.Button(buttons,text="Сақтау",style="Green.TButton",command=submit).pack(side="left")
        ttk.Button(buttons,text="Бас тарту",command=dialog.destroy).pack(side="right")

    def delete(self):
        r=self.data.get(self.selected)
        if not r:return
        if not messagebox.askyesno("Жоюды растау",f"№{r['id']} • {r['grain']} ({r['weight']} т) партиясын және оның хэштерін біржола жою керек пе?"):
            return
        try:delete_record(r["id"])
        except (ValueError,sqlite3.Error) as error:messagebox.showerror("Қате",str(error));return
        self.selected=None;self.result=None;self.draw();self.refresh()

    def show_hashes(self):
        r=self.data.get(self.selected)
        for button in (self.edit_btn,self.delete_btn):button.configure(state="normal" if r else "disabled")
        if not r:
            self.check_title.configure(text="Тізілімнен партияны таңдаңыз.")
            self.check_text.configure(state="normal");self.check_text.delete("1.0","end");self.check_text.configure(state="disabled")
            return
        self.check_title.configure(text=f"№{r['id']} • {r['grain']} — "+("Тұтастық сақталған" if r["ok"] else "Тұтастық бұзылған"))
        self.check_text.configure(state="normal");self.check_text.delete("1.0","end")
        for a in ALGORITHMS:
            status="СӘЙКЕС" if r["checks"][a] else "СӘЙКЕС ЕМЕС"
            self.check_text.insert("end",f"{a.upper()} — {status}\nБастапқы: {r['expected'][a]}\nАғымдағы: {r['actual'][a]}\n\n")
        self.check_text.configure(state="disabled")

    def tamper(self):
        if self.selected is None: return messagebox.showinfo("Таңдау","Алдымен партияны таңдаңыз.")
        if messagebox.askyesno("Оқу сынағы","Салмақты 1 тоннаға арттырып, бақылау хэштерін өзгертпеу керек пе?"):
            demo_change(self.selected);self.refresh()

    def benchmark(self):
        if self.selected is None: return messagebox.showinfo("Таңдау","Алдымен партияны таңдаңыз.")
        chosen=self.selected
        self.result=None;self.draw()
        self.run_btn.configure(state="disabled",text="Өлшеу орындалуда...")
        def work():
            try:
                result=compare(chosen)
                self.root.after(0,lambda:self.finish(result))
            except Exception as e:
                error=str(e)
                self.root.after(0,lambda:self.finish(None,error))
        threading.Thread(target=work,daemon=True).start()

    def finish(self,result,error=None):
        self.run_btn.configure(state="normal",text="Өнімділікті өлшеу")
        self.result=result
        if error:messagebox.showerror("Қате",error)
        self.draw()

    def draw(self):
        self.chart.delete("all")
        if not self.result:
            self.chart.create_text(20,30,anchor="nw",text="Нәтижені көру үшін өлшеуді бастаңыз.",fill="#60796a",font=("Arial",12));return
        width=max(250,self.chart.winfo_width())
        maximum=max(r["ms"] for r in self.result)
        for i,r in enumerate(self.result):
            y=30+i*75; length=(width-255)*r["ms"]/maximum
            self.chart.create_text(14,y+11,anchor="w",text=r["algorithm"].upper(),font=("Arial",11,"bold"),fill="#234b35")
            self.chart.create_rectangle(110,y,110+max(2,length),y+24,fill="#4c8664",outline="")
            self.chart.create_text(width-12,y+12,anchor="e",text=f"{r['ms']} мс",fill="#234b35")
            self.chart.create_text(110,y+40,anchor="w",text=f"{r['bits']} бит · {r['us']} мкс/хэш",fill="#61736a")

if __name__ == "__main__":
    init()
    root=tk.Tk()
    AstykApp(root)
    root.mainloop()
