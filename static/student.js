async function loadStudent() {
  const outEl = document.getElementById("studentOut");
  outEl.textContent = "";
  try {
    const s = await api(`/students/${window.__STUDENT_ID__}`);
    outEl.textContent = pretty(s);
  } catch (e) {
    outEl.textContent = pretty(e.data || e.message);
  }
}

async function loadEnrollments() {
  const outEl = document.getElementById("enrollmentsOut");
  outEl.textContent = "";
  try {
    const rows = await api(`/students/${window.__STUDENT_ID__}/enrollments`);
    outEl.textContent = pretty(rows);
  } catch (e) {
    outEl.textContent = pretty(e.data || e.message);
  }
}

document.getElementById("btnLoadStudent").addEventListener("click", loadStudent);
document.getElementById("btnLoadEnrollments").addEventListener("click", loadEnrollments);

// initial
loadStudent();
loadEnrollments();

