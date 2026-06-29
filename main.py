from __future__ import annotations

import csv
import re
import tkinter as tk
from dataclasses import dataclass, fields
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk
from typing import get_type_hints


APP_TITLE = "Hospital Management System"
DATA_DIR = Path(__file__).resolve().parent / "DataFiles"
DATE_RE = re.compile(r"^\d{2}-\d{2}-\d{4}$")
TIME_RE = re.compile(r"^\d{2}:\d{2}$")
CONTACT_RE = re.compile(r"^03\d{9}$")


@dataclass
class Patient:
    id: int
    name: str
    age: int
    gender: str
    contact: str
    password: str
    balance: float


@dataclass
class Doctor:
    id: int
    name: str
    specialization: str
    contact: str
    password: str
    fee: float


@dataclass
class Admin:
    id: int
    name: str
    password: str
    role: str


@dataclass
class Appointment:
    id: int
    patient_id: int
    doctor_id: int
    date: str
    time: str
    status: str


@dataclass
class Bill:
    id: int
    patient_id: int
    appointment_id: int
    amount: float
    status: str
    date: str


@dataclass
class Prescription:
    id: int
    patient_id: int
    doctor_id: int
    appointment_id: int
    medicines: str
    notes: str
    date: str


class HospitalStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(exist_ok=True)
        self.files = {
            "patients": "patients.txt",
            "doctors": "doctors.txt",
            "admins": "admin.txt",
            "appointments": "appointments.txt",
            "bills": "bills.txt",
            "prescriptions": "prescriptions.txt",
            "security": "security_log.txt",
        }
        self.load()

    def path(self, key: str) -> Path:
        return self.data_dir / self.files[key]

    def load(self) -> None:
        self.patients = self._load_records("patients", Patient, 7)
        self.doctors = self._load_records("doctors", Doctor, 6)
        self.admins = self._load_records("admins", Admin, 4)
        self.appointments = self._load_records("appointments", Appointment, 6)
        self.bills = self._load_records("bills", Bill, 6)
        self.prescriptions = self._load_prescriptions()

    def _csv_rows(self, key: str, width: int) -> list[list[str]]:
        path = self.path(key)
        path.touch(exist_ok=True)
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"(\d+\.\d{2})(?=\d+,)", r"\1\n", text)
        rows: list[list[str]] = []
        for raw in csv.reader(text.splitlines()):
            values = [value.strip() for value in raw if value.strip() != ""]
            while len(values) >= width:
                rows.append(values[:width])
                values = values[width:]
        return rows

    def _load_records(self, key: str, model: type, width: int) -> list:
        loaded = []
        for row in self._csv_rows(key, width):
            try:
                loaded.append(self._coerce(model, row))
            except ValueError:
                continue
        return loaded

    def _load_prescriptions(self) -> list[Prescription]:
        loaded = []
        for row in self._csv_rows("prescriptions", 7):
            if DATE_RE.match(row[4]):
                row = [row[0], row[1], row[2], row[3], row[5], row[6], row[4]]
            try:
                loaded.append(self._coerce(Prescription, row))
            except ValueError:
                continue
        return loaded

    def _coerce(self, model: type, row: list[str]):
        hints = get_type_hints(model)
        values = []
        for item, field in zip(row, fields(model)):
            target = hints[field.name]
            if target is int:
                values.append(int(item))
            elif target is float:
                values.append(float(item))
            else:
                values.append(item)
        return model(*values)

    def save_all(self) -> None:
        self._write("patients", self.patients)
        self._write("doctors", self.doctors)
        self._write("appointments", self.appointments)
        self._write("bills", self.bills)
        self._write("prescriptions", self.prescriptions)

    def _write(self, key: str, items: list) -> None:
        with self.path(key).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            for item in items:
                writer.writerow([getattr(item, field.name) for field in fields(item)])

    def next_id(self, items: list) -> int:
        return max([item.id for item in items], default=0) + 1

    def find(self, items: list, item_id: int):
        return next((item for item in items if item.id == item_id), None)

    def log_login(self, role: str, entered_id: int, result: str) -> None:
        stamp = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
        with self.path("security").open("a", encoding="utf-8") as handle:
            handle.write(f"{stamp},{role},{entered_id},{result}\n")

    def login(self, role: str, entered_id: int, password: str):
        groups = {"Patient": self.patients, "Doctor": self.doctors, "Admin": self.admins}
        user = next((item for item in groups[role] if item.id == entered_id and item.password == password), None)
        if user is None:
            self.log_login(role, entered_id, "FAILED")
        return user

    def book_appointment(self, patient: Patient, doctor_id: int, date: str, time: str) -> str:
        doctor = self.find(self.doctors, doctor_id)
        if doctor is None:
            raise ValueError("Doctor ID not found.")
        self._validate_date_time(date, time)
        if patient.balance < doctor.fee:
            raise ValueError("Patient balance is lower than the doctor's fee.")
        for appointment in self.appointments:
            same_slot = appointment.doctor_id == doctor_id and appointment.date == date and appointment.time == time
            if same_slot and appointment.status != "Cancelled":
                raise ValueError("This doctor already has an appointment at that time.")
        appointment = Appointment(self.next_id(self.appointments), patient.id, doctor_id, date, time, "Scheduled")
        bill = Bill(self.next_id(self.bills), patient.id, appointment.id, doctor.fee, "Unpaid", date)
        patient.balance -= doctor.fee
        self.appointments.append(appointment)
        self.bills.append(bill)
        self.save_all()
        return f"Appointment #{appointment.id} booked. Bill #{bill.id} created."

    def cancel_appointment(self, patient: Patient, appointment_id: int) -> str:
        appointment = self.find(self.appointments, appointment_id)
        if appointment is None or appointment.patient_id != patient.id:
            raise ValueError("Appointment not found for this patient.")
        if appointment.status != "Scheduled":
            raise ValueError("Only scheduled appointments can be cancelled.")
        appointment.status = "Cancelled"
        bill = next((item for item in self.bills if item.appointment_id == appointment.id), None)
        if bill and bill.status in {"Unpaid", "Paid"}:
            patient.balance += bill.amount
            bill.status = "Cancelled"
        self.save_all()
        return f"Appointment #{appointment.id} cancelled and fee refunded."

    def top_up(self, patient: Patient, amount: float) -> str:
        if amount <= 0:
            raise ValueError("Amount must be positive.")
        patient.balance += amount
        self.save_all()
        return f"Balance updated to {patient.balance:.2f}."

    def mark_appointment(self, doctor: Doctor, appointment_id: int, status: str) -> str:
        appointment = self.find(self.appointments, appointment_id)
        if appointment is None or appointment.doctor_id != doctor.id:
            raise ValueError("Appointment not found for this doctor.")
        if appointment.status != "Scheduled":
            raise ValueError("Only scheduled appointments can be updated.")
        appointment.status = status
        if status == "No-Show":
            bill = next((item for item in self.bills if item.appointment_id == appointment.id), None)
            if bill and bill.status == "Unpaid":
                bill.status = "Cancelled"
        self.save_all()
        return f"Appointment #{appointment.id} marked {status}."

    def add_prescription(self, doctor: Doctor, appointment_id: int, medicines: str, notes: str, date: str) -> str:
        appointment = self.find(self.appointments, appointment_id)
        if appointment is None or appointment.doctor_id != doctor.id:
            raise ValueError("Appointment not found for this doctor.")
        if appointment.status != "Completed":
            raise ValueError("Prescription can be written only after completion.")
        if any(item.appointment_id == appointment_id for item in self.prescriptions):
            raise ValueError("A prescription already exists for this appointment.")
        if not medicines.strip() or not notes.strip() or not DATE_RE.match(date):
            raise ValueError("Enter medicines, notes, and date as DD-MM-YYYY.")
        prescription = Prescription(
            self.next_id(self.prescriptions),
            appointment.patient_id,
            doctor.id,
            appointment.id,
            medicines.strip(),
            notes.strip(),
            date,
        )
        self.prescriptions.append(prescription)
        self.save_all()
        return f"Prescription #{prescription.id} saved."

    def add_doctor(self, name: str, spec: str, contact: str, password: str, fee: float) -> str:
        if not name.strip() or not spec.strip() or not CONTACT_RE.match(contact) or len(password) < 4 or fee <= 0:
            raise ValueError("Enter name, specialization, valid 03xxxxxxxxx contact, password, and positive fee.")
        doctor = Doctor(self.next_id(self.doctors), name.strip(), spec.strip(), contact, password, fee)
        self.doctors.append(doctor)
        self.save_all()
        return f"Doctor #{doctor.id} added."

    def remove_doctor(self, doctor_id: int) -> str:
        doctor = self.find(self.doctors, doctor_id)
        if doctor is None:
            raise ValueError("Doctor ID not found.")
        if any(item.doctor_id == doctor_id and item.status == "Scheduled" for item in self.appointments):
            raise ValueError("Cannot remove a doctor with scheduled appointments.")
        self.doctors = [item for item in self.doctors if item.id != doctor_id]
        self.save_all()
        return f"Doctor #{doctor_id} removed."

    def daily_report(self, date: str) -> str:
        if not DATE_RE.match(date):
            raise ValueError("Date must be DD-MM-YYYY.")
        appointments = sorted([item for item in self.appointments if item.date == date], key=lambda item: item.time)
        paid = [bill for bill in self.bills if bill.date == date and bill.status == "Paid"]
        unpaid = [bill for bill in self.bills if bill.date == date and bill.status == "Unpaid"]
        lines = [f"Daily report for {date}", "", f"Appointments: {len(appointments)}"]
        for appointment in appointments:
            lines.append(f"#{appointment.id} Patient {appointment.patient_id} | Doctor {appointment.doctor_id} | {appointment.time} | {appointment.status}")
        lines += [
            "",
            f"Paid bills: {len(paid)} | Revenue: {sum(item.amount for item in paid):.2f}",
            f"Unpaid bills: {len(unpaid)} | Pending: {sum(item.amount for item in unpaid):.2f}",
            f"Total patients: {len(self.patients)}",
            f"Total doctors: {len(self.doctors)}",
        ]
        return "\n".join(lines)

    def _validate_date_time(self, date: str, time: str) -> None:
        if not DATE_RE.match(date) or not TIME_RE.match(time):
            raise ValueError("Use date DD-MM-YYYY and time HH:MM.")


class HospitalApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1040x680")
        self.minsize(920, 600)
        self.configure(bg="#f4f7f9")
        self.store = HospitalStore(DATA_DIR)
        self.user = None
        self.role = tk.StringVar(value="Patient")
        self.status = tk.StringVar(value="Ready")
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        self._style()
        self.show_login()

    def _style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#f4f7f9")
        style.configure("Panel.TFrame", background="#ffffff")
        style.configure("TLabel", background="#f4f7f9", font=("Segoe UI", 10))
        style.configure("Title.TLabel", background="#f4f7f9", font=("Segoe UI", 22, "bold"), foreground="#17212b")
        style.configure("Panel.TLabel", background="#ffffff")
        style.configure("TButton", font=("Segoe UI", 10), padding=8)
        style.configure("Treeview", rowheight=28, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))

    def clear(self) -> None:
        for child in self.body.winfo_children():
            child.destroy()

    def show_login(self) -> None:
        self.clear()
        header = ttk.Frame(self.body)
        header.pack(fill="x", padx=28, pady=(26, 12))
        ttk.Label(header, text=APP_TITLE, style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text="Compact Python edition converted from the SFML project").pack(anchor="w", pady=(4, 0))

        panel = ttk.Frame(self.body, style="Panel.TFrame", padding=24)
        panel.pack(fill="x", padx=28, pady=14)
        ttk.Label(panel, text="Login", style="Panel.TLabel", font=("Segoe UI", 16, "bold")).grid(row=0, column=0, sticky="w", columnspan=2, pady=(0, 18))
        ttk.Label(panel, text="Role", style="Panel.TLabel").grid(row=1, column=0, sticky="w", pady=6)
        ttk.Combobox(panel, textvariable=self.role, values=["Patient", "Doctor", "Admin"], state="readonly", width=24).grid(row=1, column=1, sticky="w", pady=6)
        user_id = tk.StringVar(value="1")
        password = tk.StringVar(value="pass123")
        ttk.Label(panel, text="ID", style="Panel.TLabel").grid(row=2, column=0, sticky="w", pady=6)
        ttk.Entry(panel, textvariable=user_id, width=27).grid(row=2, column=1, sticky="w", pady=6)
        ttk.Label(panel, text="Password", style="Panel.TLabel").grid(row=3, column=0, sticky="w", pady=6)
        ttk.Entry(panel, textvariable=password, show="*", width=27).grid(row=3, column=1, sticky="w", pady=6)

        def sync_default(*_args) -> None:
            defaults = {"Patient": "pass123", "Doctor": "doc123", "Admin": "admin123"}
            password.set(defaults[self.role.get()])

        self.role.trace_add("write", sync_default)
        ttk.Button(panel, text="Login", command=lambda: self.login(user_id.get(), password.get())).grid(row=4, column=1, sticky="w", pady=(16, 0))

    def login(self, user_id: str, password: str) -> None:
        try:
            entered_id = int(user_id)
        except ValueError:
            self.flash("ID must be a number.", True)
            return
        user = self.store.login(self.role.get(), entered_id, password)
        if not user:
            self.flash("Invalid ID or password.", True)
            return
        self.user = user
        {"Patient": self.patient_screen, "Doctor": self.doctor_screen, "Admin": self.admin_screen}[self.role.get()]()

    def layout_dashboard(self, title: str):
        self.clear()
        top = ttk.Frame(self.body)
        top.pack(fill="x", padx=22, pady=(18, 10))
        ttk.Label(top, text=title, style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="Logout", command=self.show_login).pack(side="right")
        notebook = ttk.Notebook(self.body)
        notebook.pack(fill="both", expand=True, padx=22, pady=(0, 10))
        footer = ttk.Label(self.body, textvariable=self.status, anchor="w")
        footer.pack(fill="x", padx=22, pady=(0, 12))
        return notebook

    def patient_screen(self) -> None:
        patient: Patient = self.user
        notebook = self.layout_dashboard(f"Patient Portal - {patient.name}")
        self.table_tab(notebook, "Appointments", lambda: [a for a in self.store.appointments if a.patient_id == patient.id])
        self.table_tab(notebook, "Bills", lambda: [b for b in self.store.bills if b.patient_id == patient.id])
        self.table_tab(notebook, "Prescriptions", lambda: [p for p in self.store.prescriptions if p.patient_id == patient.id])
        self.table_tab(notebook, "Doctors", lambda: self.store.doctors)
        actions = ttk.Frame(notebook, padding=18)
        notebook.add(actions, text="Actions")
        self.form(actions, "Book Appointment", [("Doctor ID", ""), ("Date", "26-06-2026"), ("Time", "09:30")],
                  lambda v: self.run_action(lambda: self.store.book_appointment(patient, int(v["Doctor ID"]), v["Date"], v["Time"]), self.patient_screen))
        self.form(actions, "Cancel Appointment", [("Appointment ID", "")],
                  lambda v: self.run_action(lambda: self.store.cancel_appointment(patient, int(v["Appointment ID"])), self.patient_screen), start_row=5)
        self.form(actions, "Top Up Balance", [("Amount", "1000")],
                  lambda v: self.run_action(lambda: self.store.top_up(patient, float(v["Amount"])), self.patient_screen), start_row=9)

    def doctor_screen(self) -> None:
        doctor: Doctor = self.user
        notebook = self.layout_dashboard(f"Doctor Portal - {doctor.name}")
        self.table_tab(notebook, "My Appointments", lambda: [a for a in self.store.appointments if a.doctor_id == doctor.id])
        history = ttk.Frame(notebook, padding=18)
        notebook.add(history, text="Patient History")
        patient_id = tk.StringVar()
        ttk.Label(history, text="Patient ID").grid(row=0, column=0, sticky="w")
        ttk.Entry(history, textvariable=patient_id).grid(row=0, column=1, sticky="w", padx=8)
        output = tk.Text(history, height=22, wrap="word")
        output.grid(row=2, column=0, columnspan=3, sticky="nsew", pady=12)
        history.rowconfigure(2, weight=1)
        history.columnconfigure(2, weight=1)
        ttk.Button(history, text="Show", command=lambda: self.show_history(patient_id.get(), output)).grid(row=0, column=2, sticky="w")
        actions = ttk.Frame(notebook, padding=18)
        notebook.add(actions, text="Actions")
        self.form(actions, "Mark Completed", [("Appointment ID", "")],
                  lambda v: self.run_action(lambda: self.store.mark_appointment(doctor, int(v["Appointment ID"]), "Completed"), self.doctor_screen))
        self.form(actions, "Mark No-Show", [("Appointment ID", "")],
                  lambda v: self.run_action(lambda: self.store.mark_appointment(doctor, int(v["Appointment ID"]), "No-Show"), self.doctor_screen), start_row=4)
        self.form(actions, "Write Prescription", [("Appointment ID", ""), ("Medicines", ""), ("Notes", ""), ("Date", datetime.now().strftime("%d-%m-%Y"))],
                  lambda v: self.run_action(lambda: self.store.add_prescription(doctor, int(v["Appointment ID"]), v["Medicines"], v["Notes"], v["Date"]), self.doctor_screen), start_row=8)

    def admin_screen(self) -> None:
        admin: Admin = self.user
        notebook = self.layout_dashboard(f"Admin Portal - {admin.name}")
        self.table_tab(notebook, "Patients", lambda: self.store.patients)
        self.table_tab(notebook, "Doctors", lambda: self.store.doctors)
        self.table_tab(notebook, "Appointments", lambda: self.store.appointments)
        self.table_tab(notebook, "Bills", lambda: self.store.bills)
        actions = ttk.Frame(notebook, padding=18)
        notebook.add(actions, text="Actions")
        self.form(actions, "Add Doctor", [("Name", ""), ("Specialization", ""), ("Contact", "03000000000"), ("Password", ""), ("Fee", "1500")],
                  lambda v: self.run_action(lambda: self.store.add_doctor(v["Name"], v["Specialization"], v["Contact"], v["Password"], float(v["Fee"])), self.admin_screen))
        self.form(actions, "Remove Doctor", [("Doctor ID", "")],
                  lambda v: self.run_action(lambda: self.store.remove_doctor(int(v["Doctor ID"])), self.admin_screen), start_row=8)
        report = ttk.Frame(notebook, padding=18)
        notebook.add(report, text="Daily Report")
        date = tk.StringVar(value="26-06-2026")
        ttk.Label(report, text="Date").pack(anchor="w")
        ttk.Entry(report, textvariable=date, width=20).pack(anchor="w", pady=6)
        output = tk.Text(report, height=26, wrap="word")
        output.pack(fill="both", expand=True, pady=10)
        ttk.Button(report, text="Generate", command=lambda: self.write_report(date.get(), output)).pack(anchor="w")

    def table_tab(self, notebook: ttk.Notebook, title: str, source) -> None:
        frame = ttk.Frame(notebook, padding=14)
        notebook.add(frame, text=title)
        items = source()
        columns = [field.name for field in fields(items[0])] if items else ["No records"]
        tree = ttk.Treeview(frame, columns=columns, show="headings")
        tree.pack(fill="both", expand=True)
        for column in columns:
            tree.heading(column, text=column.replace("_", " ").title())
            tree.column(column, width=130, anchor="w")
        for item in items:
            tree.insert("", "end", values=[getattr(item, field.name) for field in fields(item)])

    def form(self, parent, title: str, specs: list[tuple[str, str]], command, start_row: int = 0) -> None:
        ttk.Label(parent, text=title, font=("Segoe UI", 13, "bold")).grid(row=start_row, column=0, sticky="w", pady=(0, 8), columnspan=3)
        values = {}
        for offset, (label, default) in enumerate(specs, start=1):
            values[label] = tk.StringVar(value=default)
            ttk.Label(parent, text=label).grid(row=start_row + offset, column=0, sticky="w", pady=3)
            ttk.Entry(parent, textvariable=values[label], width=32).grid(row=start_row + offset, column=1, sticky="w", pady=3, padx=8)
        ttk.Button(parent, text="Submit", command=lambda: command({k: v.get() for k, v in values.items()})).grid(row=start_row + len(specs) + 1, column=1, sticky="w", pady=(8, 18), padx=8)

    def show_history(self, patient_id: str, output: tk.Text) -> None:
        output.delete("1.0", "end")
        try:
            pid = int(patient_id)
        except ValueError:
            output.insert("end", "Enter a numeric patient ID.")
            return
        appointments = sorted([item for item in self.store.appointments if item.patient_id == pid], key=lambda item: item.date)
        if not appointments:
            output.insert("end", "No medical history found.")
            return
        for appointment in appointments:
            output.insert("end", f"Appointment #{appointment.id} | Doctor {appointment.doctor_id} | {appointment.date} {appointment.time} | {appointment.status}\n")
            pres = next((item for item in self.store.prescriptions if item.appointment_id == appointment.id), None)
            if pres:
                output.insert("end", f"Prescription: {pres.medicines}\nNotes: {pres.notes}\n")
            output.insert("end", "\n")

    def write_report(self, date: str, output: tk.Text) -> None:
        try:
            text = self.store.daily_report(date)
        except ValueError as exc:
            self.flash(str(exc), True)
            return
        output.delete("1.0", "end")
        output.insert("end", text)

    def run_action(self, action, refresh) -> None:
        try:
            message = action()
        except (ValueError, TypeError) as exc:
            self.flash(str(exc), True)
            return
        self.flash(message)
        refresh()

    def flash(self, message: str, error: bool = False) -> None:
        self.status.set(message)
        if error:
            messagebox.showerror(APP_TITLE, message)
        else:
            messagebox.showinfo(APP_TITLE, message)


if __name__ == "__main__":
    HospitalApp().mainloop()
