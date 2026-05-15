document.getElementById("btnSubmitApp").addEventListener("click", async () => {
  const payload = {
    full_name: $("appFullName").value.trim(),
    email: $("appEmail").value.trim(),
    program: $("appProgram").value.trim(),
  };
  const outEl = $("appSubmitOut");
  outEl.textContent = "";
  try {
    const out = await api("/applications", { method: "POST", body: payload, auth: false });
    outEl.textContent = pretty(out);
  } catch (e) {
    outEl.textContent = pretty(e.data || e.message);
  }
});

