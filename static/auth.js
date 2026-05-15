async function renderAuthState() {
  const t = getToken();
  const tokenState = document.getElementById("tokenState");
  if (tokenState) tokenState.textContent = t ? `${t.slice(0, 18)}…${t.slice(-10)}` : "—";

  const meState = document.getElementById("meState");
  if (!meState) return;

  if (!t) {
    meState.textContent = "—";
    return;
  }
  try {
    const me = await api("/me");
    meState.textContent = `${me.email} (${me.role})`;
  } catch {
    meState.textContent = "token invalid";
  }
}

function wireAuth() {
  const btnLogin = document.getElementById("btnLogin");
  const btnLogout = document.getElementById("btnLogout");

  if (btnLogin) {
    btnLogin.addEventListener("click", async () => {
      const email = $("loginEmail").value.trim();
      const password = $("loginPassword").value;
      try {
        const tok = await api("/auth/login", { method: "POST", body: { email, password }, auth: false });
        setToken(tok.access_token);
        await renderAuthState();
      } catch (e) {
        alert(pretty(e.data || e.message));
      }
    });
  }

  if (btnLogout) {
    btnLogout.addEventListener("click", async () => {
      setToken("");
      await renderAuthState();
    });
  }
}

wireAuth();
renderAuthState();

