document.getElementById("btnLoadApps").addEventListener("click", async () => {
  const outEl = $("appsOut");
  outEl.textContent = "";
  try {
    const out = await api("/applications");
    outEl.textContent = pretty(out);
  } catch (e) {
    outEl.textContent = pretty(e.data || e.message);
  }
});

document.getElementById("btnApprove").addEventListener("click", async () => {
  const outEl = $("appsOut");
  const id = Number($("approveId").value);
  outEl.textContent = "";
  try {
    const out = await api(`/applications/${id}/approve`, { method: "POST" });
    outEl.textContent = pretty(out);
    $("enrollStudentId").value = out.id;
  } catch (e) {
    outEl.textContent = pretty(e.data || e.message);
  }
});

document.getElementById("btnCreateCourse").addEventListener("click", async () => {
  const outEl = $("deanOut");
  outEl.textContent = "";
  const payload = { code: $("courseCode").value.trim(), title: $("courseTitle").value.trim() };
  try {
    const out = await api("/courses", { method: "POST", body: payload });
    outEl.textContent = pretty(out);
    $("enrollCourseId").value = out.id;
  } catch (e) {
    outEl.textContent = pretty(e.data || e.message);
  }
});

document.getElementById("btnEnroll").addEventListener("click", async () => {
  const outEl = $("deanOut");
  outEl.textContent = "";
  const courseId = Number($("enrollCourseId").value);
  const student_id = Number($("enrollStudentId").value);
  try {
    const out = await api(`/courses/${courseId}/enroll`, { method: "POST", body: { student_id } });
    outEl.textContent = pretty(out);
  } catch (e) {
    outEl.textContent = pretty(e.data || e.message);
  }
});

