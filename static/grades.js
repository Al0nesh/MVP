document.getElementById("btnCreateGrade").addEventListener("click", async () => {
  const outEl = $("gradesOut");
  outEl.textContent = "";
  const payload = { enrollment_id: Number($("gradeEnrollmentId").value), value: Number($("gradeValue").value) };
  try {
    const out = await api("/grades", { method: "POST", body: payload });
    outEl.textContent = pretty(out);
    $("gradeId").value = out.id;
  } catch (e) {
    outEl.textContent = pretty(e.data || e.message);
  }
});

document.getElementById("btnUpdateGrade").addEventListener("click", async () => {
  const outEl = $("gradesOut");
  outEl.textContent = "";
  const gradeId = Number($("gradeId").value);
  const value = Number($("gradeNewValue").value);
  try {
    const out = await api(`/grades/${gradeId}`, { method: "PUT", body: { value } });
    outEl.textContent = pretty(out);
  } catch (e) {
    outEl.textContent = pretty(e.data || e.message);
  }
});

document.getElementById("btnLoadStudentGrades").addEventListener("click", async () => {
  const outEl = $("gradesOut");
  outEl.textContent = "";
  const studentId = Number($("gradesStudentId").value);
  try {
    const out = await api(`/students/${studentId}/grades`);
    outEl.textContent = pretty(out);
  } catch (e) {
    outEl.textContent = pretty(e.data || e.message);
  }
});

