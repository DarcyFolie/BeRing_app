/* La salle d'appel : le micro monte (PCM 16 kHz), la voix de BeRing descend
   (PCM 24 kHz), le logo vit avec les deux voix. Les textes viennent du bloc
   JSON #textes que le serveur écrit dans la langue du membre. */
(function () {
  "use strict";

  const T = JSON.parse(document.getElementById("textes").textContent);
  const salle = document.querySelector(".salle");
  const etat = document.getElementById("etat");
  const entrer = document.getElementById("entrer");
  if (!entrer) return;                     // lien invalide : rien à faire
  const raccrocher = document.getElementById("raccrocher");
  const voir = document.getElementById("voir");
  const texte = document.getElementById("transcription");
  const parties = document.querySelectorAll("#parties li");

  let ws = null;
  let audio = null;                        // un seul contexte audio, au rythme de l'appareil
  let flux = null;
  let micro = null;
  let analyseA = null;                     // le membre
  let analyseB = null;                     // BeRing
  let sortieB = null;
  let prochain = 0;                        // quand jouer le prochain morceau de voix
  let enCours = [];                        // les morceaux programmés (à couper si on l'interrompt)
  let fini = false;
  let ligne = null;                        // la ligne de transcription en cours
  let quiLigne = null;

  function dire(message) { etat.textContent = message; }

  function poser(n) {
    parties.forEach(function (li) {
      const k = Number(li.dataset.n);
      li.classList.toggle("active", k === n);
      li.classList.toggle("faite", k < n);
    });
  }

  // ── Le logo vivant ────────────────────────────────────────────────────────
  const tampon = new Uint8Array(1024);
  let lisseA = 0, lisseB = 0;
  function niveau(analyse) {
    if (!analyse) return 0;
    analyse.getByteTimeDomainData(tampon);
    let somme = 0;
    for (let i = 0; i < tampon.length; i++) {
      const x = (tampon[i] - 128) / 128;
      somme += x * x;
    }
    return Math.min(1, Math.sqrt(somme / tampon.length) * 4);
  }
  function animer() {
    lisseA = lisseA * 0.7 + niveau(analyseA) * 0.3;
    lisseB = lisseB * 0.7 + niveau(analyseB) * 0.3;
    salle.style.setProperty("--voix-a", lisseA.toFixed(3));
    salle.style.setProperty("--voix-b", lisseB.toFixed(3));
    if (!fini) {
      if (lisseB > 0.05) dire(T.parle);
      else if (salle.dataset.etat === "appel") dire(T.ecoute);
      requestAnimationFrame(animer);
    }
  }

  // ── La voix de BeRing ─────────────────────────────────────────────────────
  function jouer(octets) {
    const pcm = new Int16Array(octets);
    if (!pcm.length) return;
    const morceau = audio.createBuffer(1, pcm.length, 24000);
    const canal = morceau.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) canal[i] = pcm[i] / 0x8000;
    const source = audio.createBufferSource();
    source.buffer = morceau;
    source.connect(sortieB);
    prochain = Math.max(prochain, audio.currentTime + 0.05);
    source.start(prochain);
    prochain += morceau.duration;
    enCours.push(source);
    source.onended = function () { enCours = enCours.filter(function (s) { return s !== source; }); };
  }
  function couper() {
    enCours.forEach(function (s) { try { s.stop(); } catch (e) { /* déjà fini */ } });
    enCours = [];
    prochain = 0;
  }

  // ── La transcription ──────────────────────────────────────────────────────
  function ecrire(qui, morceau) {
    if (qui !== quiLigne || !ligne) {
      ligne = document.createElement("p");
      ligne.className = qui;
      const nom = document.createElement("b");
      nom.textContent = (qui === "membre" ? T.vous : "BeRing") + " : ";
      ligne.appendChild(nom);
      ligne.appendChild(document.createTextNode(""));
      texte.appendChild(ligne);
      quiLigne = qui;
    }
    ligne.lastChild.textContent += morceau;
    texte.scrollTop = texte.scrollHeight;
  }

  // ── L'appel ───────────────────────────────────────────────────────────────
  async function commencer() {
    entrer.disabled = true;
    try {
      flux = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (e) {
      entrer.disabled = false;
      dire(T.micro);
      return;
    }
    audio = new (window.AudioContext || window.webkitAudioContext)();
    await audio.audioWorklet.addModule("/salle-micro.js");
    const source = audio.createMediaStreamSource(flux);
    analyseA = audio.createAnalyser();
    analyseA.fftSize = 1024;
    micro = new AudioWorkletNode(audio, "micro-bering");
    source.connect(analyseA);
    source.connect(micro);
    // Un nœud qui n'aboutit nulle part peut être endormi : on le relie, à volume nul.
    const muet = audio.createGain();
    muet.gain.value = 0;
    micro.connect(muet);
    muet.connect(audio.destination);
    sortieB = audio.createGain();
    analyseB = audio.createAnalyser();
    analyseB.fftSize = 1024;
    sortieB.connect(analyseB);
    analyseB.connect(audio.destination);

    salle.dataset.etat = "connexion";
    entrer.hidden = true;
    dire(T.connexion);
    requestAnimationFrame(animer);

    const adresse = (location.protocol === "https:" ? "wss://" : "ws://") + location.host
      + location.pathname.replace(/\/$/, "") + "/ws";
    ws = new WebSocket(adresse);
    ws.binaryType = "arraybuffer";
    micro.port.onmessage = function (ev) {
      if (ws && ws.readyState === WebSocket.OPEN && salle.dataset.etat === "appel") ws.send(ev.data);
    };
    ws.onmessage = function (ev) {
      if (typeof ev.data !== "string") { jouer(ev.data); return; }
      const m = JSON.parse(ev.data);
      if (m.t === "pret" || m.t === "partie") {
        salle.dataset.etat = "appel";
        raccrocher.hidden = false;
        voir.hidden = false;
        poser(m.n || m.partie || 1);
        quiLigne = null;
      } else if (m.t === "texte") {
        ecrire(m.qui, m.texte);
      } else if (m.t === "interrompu") {
        couper();
        quiLigne = null;
      } else if (m.t === "fin") {
        terminer(T["fin_" + m.raison] || T.fin_termine);
      }
    };
    ws.onclose = function () {
      if (!fini) terminer(T.coupe, true);
    };
  }

  function terminer(message, reprendre) {
    fini = true;
    salle.classList.add("fini");
    salle.dataset.etat = "fin";
    raccrocher.hidden = true;
    dire(message);
    if (flux) flux.getTracks().forEach(function (p) { p.stop(); });
    // On laisse finir la dernière phrase de BeRing avant de fermer le son.
    const reste = audio ? Math.max(0, prochain - audio.currentTime) : 0;
    setTimeout(function () { if (audio) audio.close(); }, reste * 1000 + 300);
    if (ws && ws.readyState === WebSocket.OPEN) ws.close();
    salle.style.setProperty("--voix-a", "0");
    salle.style.setProperty("--voix-b", "0");
    if (reprendre) {
      entrer.textContent = T.reprendre;
      entrer.hidden = false;
      entrer.disabled = false;
      entrer.onclick = function () { location.reload(); };
    }
  }

  entrer.addEventListener("click", function () { if (!fini) commencer(); });
  raccrocher.addEventListener("click", function () {
    raccrocher.disabled = true;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ t: "raccrocher" }));
    else terminer(T.fin_raccroche);
  });
  voir.addEventListener("click", function () {
    texte.hidden = !texte.hidden;
    voir.textContent = texte.hidden ? T.voir : T.cacher;
    if (!texte.hidden) texte.scrollTop = texte.scrollHeight;
  });
})();
