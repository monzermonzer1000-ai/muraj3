from flask import Flask, render_template, request, redirect, url_for, session, send_from_directory, flash
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3, os, hashlib, uuid, hmac

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "muraj3.db")
UPLOAD = os.path.join(BASE, "uploads")
os.makedirs(UPLOAD, exist_ok=True)
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=20 * 1024 * 1024)
if os.environ.get("RENDER") or os.environ.get("VERCEL"):
    app.config["SESSION_COOKIE_SECURE"] = True

GRADES = [
 {"slug":"grade-1","name":"الصف الأول","stage":"المرحلة الابتدائية","level":"ابتدائي"},
 {"slug":"grade-2","name":"الصف الثاني","stage":"المرحلة الابتدائية","level":"ابتدائي"},
 {"slug":"grade-3","name":"الصف الثالث","stage":"المرحلة الابتدائية","level":"ابتدائي"},
 {"slug":"grade-4","name":"الصف الرابع","stage":"المرحلة الابتدائية","level":"ابتدائي"},
 {"slug":"grade-5","name":"الصف الخامس","stage":"المرحلة الابتدائية","level":"ابتدائي"},
 {"slug":"grade-6","name":"الصف السادس","stage":"المرحلة الابتدائية","level":"ابتدائي"},
 {"slug":"grade-7","name":"الأول متوسط","stage":"المرحلة المتوسطة","level":"متوسط"},
 {"slug":"grade-8","name":"الثاني متوسط","stage":"المرحلة المتوسطة","level":"متوسط"},
 {"slug":"grade-9","name":"الثالث متوسط","stage":"المرحلة المتوسطة","level":"متوسط"},
 {"slug":"grade-10","name":"الأول الثانوي","stage":"المرحلة الثانوية","level":"ثانوي"},
 {"slug":"grade-11","name":"الثاني الثانوي","stage":"المرحلة الثانوية","level":"ثانوي"},
 {"slug":"grade-12","name":"الثالث الثانوي","stage":"المرحلة الثانوية","level":"ثانوي"},
]
PRIMARY = ["اللغة العربية","اللغة الإنجليزية","الرياضيات","التربية الإسلامية","العلوم","التربية الفنية","التربية التقنية"]
MIDDLE = ["اللغة العربية","اللغة الإنجليزية","الرياضيات","التربية الإسلامية","العلوم","التاريخ","الجغرافيا","الحاسوب"]
SECONDARY = ["اللغة العربية","اللغة الإنجليزية","التربية الإسلامية","الرياضيات","الفيزياء","الكيمياء","الأحياء","التاريخ","الجغرافيا","الحاسوب"]
SUBJECTS = {g["slug"]: (PRIMARY if g["level"]=="ابتدائي" else MIDDLE if g["level"]=="متوسط" else SECONDARY) for g in GRADES}
SUBJECTS["grade-12"] = ["اللغة العربية","اللغة الإنجليزية","التربية الإسلامية","الرياضيات المتخصصة","الرياضيات الأساسية","الفيزياء","الكيمياء","الأحياء","التاريخ","الجغرافيا"]

def db():
    if DATABASE_URL:
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(DATABASE_URL, row_factory=dict_row)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def execute(c, sql, params=()):
    return c.execute(sql.replace("?", "%s") if DATABASE_URL else sql, params)

def init():
    c = db()
    if DATABASE_URL:
        statements = [
          "CREATE TABLE IF NOT EXISTS students(id SERIAL PRIMARY KEY,name TEXT NOT NULL,email TEXT NOT NULL UNIQUE,password TEXT NOT NULL)",
          "CREATE TABLE IF NOT EXISTS materials(id SERIAL PRIMARY KEY,title TEXT NOT NULL,subject TEXT NOT NULL,track TEXT NOT NULL,filename TEXT NOT NULL)",
          "CREATE TABLE IF NOT EXISTS exams(id SERIAL PRIMARY KEY,title TEXT NOT NULL,subject TEXT NOT NULL,track TEXT NOT NULL,filename TEXT)",
          "CREATE TABLE IF NOT EXISTS questions(id SERIAL PRIMARY KEY,question TEXT NOT NULL,subject TEXT NOT NULL,track TEXT NOT NULL,answer TEXT NOT NULL)"
        ]
        for sql in statements: c.execute(sql)
    else:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,email TEXT NOT NULL UNIQUE,password TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS materials(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,subject TEXT NOT NULL,track TEXT NOT NULL,filename TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS exams(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,subject TEXT NOT NULL,track TEXT NOT NULL,filename TEXT);
        CREATE TABLE IF NOT EXISTS questions(id INTEGER PRIMARY KEY AUTOINCREMENT,question TEXT NOT NULL,subject TEXT NOT NULL,track TEXT NOT NULL,answer TEXT NOT NULL);
        """)
    # Preserve existing content by assigning old records to grade 12.
    if DATABASE_URL:
        for table in ("materials", "exams", "questions"):
            c.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS grade TEXT NOT NULL DEFAULT 'grade-12'")
    else:
        for table in ("materials", "exams", "questions"):
            try: execute(c, f"ALTER TABLE {table} ADD COLUMN grade TEXT NOT NULL DEFAULT 'grade-12'")
            except sqlite3.OperationalError: pass
    c.commit()
    c.close()

def password_hash(value):
    return generate_password_hash(value, method="scrypt")

def verify_password(stored, supplied):
    # Upgrade legacy unsalted SHA-256 hashes at the next successful login.
    if len(stored) == 64 and all(ch in "0123456789abcdef" for ch in stored.lower()):
        legacy = hmac.compare_digest(stored, hashlib.sha256(supplied.encode("utf-8")).hexdigest())
        return legacy, legacy
    try:
        return check_password_hash(stored, supplied), False
    except (ValueError, TypeError):
        return False, False

def get_grade(slug):
    return next((g for g in GRADES if g["slug"] == slug), None)

def is_admin():
    return session.get("admin") is True

def page_data(grade=None, subject=None):
    c = db()
    materials = exams = questions = []
    if grade:
        materials = execute(c, "SELECT * FROM materials WHERE grade=? ORDER BY id DESC", (grade["slug"],)).fetchall()
        exams = execute(c, "SELECT * FROM exams WHERE grade=? ORDER BY id DESC", (grade["slug"],)).fetchall()
        questions = execute(c, "SELECT * FROM questions WHERE grade=? ORDER BY id DESC", (grade["slug"],)).fetchall()
        if subject:
            materials = [x for x in materials if x["subject"] == subject]
            exams = [x for x in exams if x["subject"] == subject]
            questions = [x for x in questions if x["subject"] == subject]
    c.close()
    return materials, exams, questions

init()

@app.route("/health")
def health():
    return {"status":"ok"}

@app.route("/")
def home():
    return render_template("index.html", grades=GRADES, subjects=SUBJECTS, selected_grade=None,
      selected_subject=None, materials=[], exams=[], questions=[], student=session.get("student"))

@app.route("/grade/<slug>")
def grade_page(slug):
    grade = get_grade(slug)
    if not grade: return redirect(url_for("home"))
    subject = request.args.get("subject", "").strip()
    if subject and subject not in SUBJECTS[slug]: subject = ""
    materials, exams, questions = page_data(grade, subject)
    return render_template("index.html", grades=GRADES, subjects=SUBJECTS, selected_grade=grade,
      selected_subject=subject, materials=materials, exams=exams, questions=questions,
      student=session.get("student"))

@app.route("/register", methods=["POST"])
def register():
    name=request.form.get("name","").strip()
    email=request.form.get("email","").strip().lower()
    password=request.form.get("password","")
    if not name or not email or len(password)<6:
        flash("أدخل الاسم والبريد وكلمة مرور من 6 أحرف على الأقل.")
        return redirect(request.referrer or url_for("home"))
    c=db()
    try:
        execute(c,"INSERT INTO students(name,email,password) VALUES(?,?,?)",(name,email,password_hash(password)))
        c.commit(); session["student"]=email; flash("تم إنشاء حسابك بنجاح.")
    except Exception:
        c.rollback(); flash("تعذر إنشاء الحساب. تحقق من البريد فقد يكون مستخدماً.")
    c.close()
    return redirect(request.referrer or url_for("home"))

@app.route("/login", methods=["POST"])
def login():
    email=request.form.get("email","").strip().lower()
    password=request.form.get("password","")
    c=db(); row=execute(c,"SELECT * FROM students WHERE email=?",(email,)).fetchone()
    valid, legacy = verify_password(row["password"], password) if row else (False, False)
    if valid:
        if legacy:
            execute(c,"UPDATE students SET password=? WHERE email=?",(password_hash(password),email)); c.commit()
        session["student"]=email; flash("مرحباً بك في مُراجِع.")
    else: flash("بيانات الدخول غير صحيحة.")
    c.close()
    return redirect(request.referrer or url_for("home"))

@app.route("/logout")
def logout():
    session.pop("student",None)
    return redirect(url_for("home"))

@app.route("/admin", methods=["GET","POST"])
def admin():
    if request.method=="POST" and request.form.get("action")=="login":
        expected=os.environ.get("ADMIN_PASSWORD")
        if expected and request.form.get("password")==expected:
            session["admin"]=True
            return redirect(url_for("admin"))
        flash("كلمة مرور المدير غير صحيحة أو لم يتم ضبط ADMIN_PASSWORD.")
    if not is_admin(): return render_template("admin_login.html")
    c=db()
    counts={k:execute(c,f"SELECT COUNT(*) AS n FROM {k}").fetchone()["n"] for k in ("students","materials","exams","questions")}
    mats=execute(c,"SELECT * FROM materials ORDER BY id DESC").fetchall()
    exams=execute(c,"SELECT * FROM exams ORDER BY id DESC").fetchall()
    c.close()
    return render_template("admin.html",counts=counts,grades=GRADES,subjects=SUBJECTS,materials=mats,exams=exams)

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin",None)
    return redirect(url_for("home"))

def valid_grade_subject(grade, subject):
    return get_grade(grade) is not None and subject in SUBJECTS.get(grade, [])

@app.route("/admin/material", methods=["POST"])
def add_material():
    if not is_admin(): return redirect(url_for("admin"))
    f=request.files.get("file"); title=request.form.get("title","").strip()
    subject=request.form.get("subject","").strip(); grade=request.form.get("grade","")
    if not title or not valid_grade_subject(grade,subject) or not f or not f.filename.lower().endswith(".pdf"):
        flash("اختر الصف والمادة واكتب العنوان وارفع ملف PDF صحيحاً."); return redirect(url_for("admin"))
    safe_name=secure_filename(f.filename)
    if not safe_name: flash("اسم الملف غير صالح."); return redirect(url_for("admin"))
    filename=f"{uuid.uuid4().hex}_{safe_name}"
    f.save(os.path.join(UPLOAD,filename))
    c=db(); execute(c,"INSERT INTO materials(title,subject,track,filename,grade) VALUES(?,?,?,?,?)",(title,subject,"مشترك",filename,grade)); c.commit(); c.close()
    flash("تمت إضافة المذكرة للصف المحدد."); return redirect(url_for("admin"))

@app.route("/admin/exam", methods=["POST"])
def add_exam():
    if not is_admin(): return redirect(url_for("admin"))
    f=request.files.get("file"); title=request.form.get("title","").strip()
    subject=request.form.get("subject","").strip(); grade=request.form.get("grade","")
    filename=None
    if not title or not valid_grade_subject(grade,subject):
        flash("أدخل عنوان الامتحان واختر الصف والمادة."); return redirect(url_for("admin"))
    if f and f.filename:
        if not f.filename.lower().endswith(".pdf"):
            flash("ملف الامتحان يجب أن يكون PDF."); return redirect(url_for("admin"))
        safe_name=secure_filename(f.filename)
        if not safe_name: flash("اسم الملف غير صالح."); return redirect(url_for("admin"))
        filename=f"{uuid.uuid4().hex}_{safe_name}"; f.save(os.path.join(UPLOAD,filename))
    c=db(); execute(c,"INSERT INTO exams(title,subject,track,filename,grade) VALUES(?,?,?,?,?)",(title,subject,"مشترك",filename,grade)); c.commit(); c.close()
    flash("تمت إضافة الامتحان."); return redirect(url_for("admin"))

@app.route("/admin/question", methods=["POST"])
def add_question():
    if not is_admin(): return redirect(url_for("admin"))
    question=request.form.get("question","").strip(); answer=request.form.get("answer","").strip()
    subject=request.form.get("subject","").strip(); grade=request.form.get("grade","")
    if not question or not answer or not valid_grade_subject(grade,subject):
        flash("أكمل السؤال والإجابة والصف والمادة."); return redirect(url_for("admin"))
    c=db(); execute(c,"INSERT INTO questions(question,subject,track,answer,grade) VALUES(?,?,?,?,?)",(question,subject,"مشترك",answer,grade)); c.commit(); c.close()
    flash("تم حفظ السؤال."); return redirect(url_for("admin"))

@app.route("/check-answer", methods=["POST"])
def check_answer():
    data=request.get_json(silent=True) or {}
    try: question_id=int(data.get("question_id", 0))
    except (TypeError, ValueError): return {"correct":False,"message":"طلب غير صالح."}, 400
    grade=(data.get("grade") or "").strip()
    if not get_grade(grade): return {"correct":False,"message":"الصف غير صالح."}, 400
    c=db()
    row=execute(c,"SELECT answer FROM questions WHERE id=? AND grade=?",(question_id,grade)).fetchone()
    c.close()
    if not row: return {"correct":False,"message":"السؤال غير متاح."}, 404
    supplied=" ".join(str(data.get("answer") or "").strip().casefold().split())
    expected=" ".join(str(row["answer"] or "").strip().casefold().split())
    correct=bool(supplied) and hmac.compare_digest(supplied.encode('utf-8'), expected.encode('utf-8'))
    return {"correct":correct,"message":"إجابة صحيحة." if correct else "إجابة غير صحيحة، حاول مرة أخرى."}


@app.route("/files/<path:name>")
def files(name):
    return send_from_directory(UPLOAD,name,as_attachment=False)

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)))
