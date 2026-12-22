/* La salle d'appel, comme un vrai appel : salle d'attente (aperçu, micro,
   caméra), puis l'appel (BeRing en grand, votre vignette en bas à droite,
   messages dans un panneau, raccrocher), puis la fin.

   Le micro monte (PCM 16 kHz) ; la voix de BeRing descend (PCM 24 kHz). La
   caméra ne sert qu'à votre vignette : rien n'en part. Les textes viennent du
   bloc JSON #textes, dans les trois langues : on choisit la sienne dans la
   salle d'attente, avant de lancer l'appel. */
(function () {
  "use strict";

  const D = JSON.parse(document.getElementById("textes").textContent);
  let T = D.textes[D.langue];
  const $ = function (id) { return document.getElementById(id); };
  const salle = document.querySelector(".salle");
  const entrer = $("entrer");
  if (!entrer) return;                     // lien invalide : rien à faire

  const parties = document.querySelectorAll("#parties li");
  const fil = $("fil");
  const video = $("video");

  let ws = null;
  let audio = null;                        // un seul contexte audio, au rythme de l'appareil
  let fluxMicro = null;
  let fluxCamera = null;
  let analyseA = null;                     // vous
  let analyseB = null;                     // BeRing
  let sortieB = null;
  let prochain = 0;                        // quand jouer le prochain morceau de voix
  let enCours = [];                        // les morceaux programmés (coupés si on l'interrompt)
  let fini = false;
  let cloture = null;                      // la fin est décidée : on attend la dernière phrase
  let muet = false;
  let camera = false;
  let debut = 0;
  let minuteur = null;
  let enTrain = { qui: null, texte: "" };  // le message qui se dit, pas encore affiché
  let choisie = null;                      // la langue choisie ici (sinon, celle du membre)

  // ── La langue de l'écran ──────────────────────────────────────────────────
  const choix = document.querySelector("select.langue");
  function traduire(langue) {
    T = D.textes[langue];
    document.documentElement.lang = langue;
    document.title = T.titre;
    document.querySelectorAll("[data-t]").forEach(function (e) { e.textContent = T[e.dataset.t]; });
    document.querySelectorAll("[data-titre]").forEach(function (e) {
      const titre = T[e.dataset.titre];
      e.setAttribute("aria-label", titre);
      if (e.id === "message") e.placeholder = titre; else e.title = titre;
    });
    parties.forEach(function (li) { li.textContent = T.parties[Number(li.dataset.n) - 1]; });
    poserMicro();                          // leurs titres dépendent de leur état
    poserCamera();
  }
  choix.addEventListener("change", function () {
    choisie = choix.value;                 // la ligne s'ouvrira dans cette langue
    traduire(choisie);
  });

  // ── Les boutons à deux états ──────────────────────────────────────────────
  function poserMicro() {
    ["a-micro", "micro"].forEach(function (id) {
      const b = $(id);
      b.innerHTML = D.icones[muet ? "micro_off" : "micro"];
      b.classList.toggle("eteint", muet);
      b.title = b.ariaLabel = muet ? T.micro_on : T.micro_off;
      b.setAttribute("aria-pressed", String(muet));
    });
    $("muet-ico").hidden = !muet;
    $("muet-bandeau").hidden = !muet || salle.dataset.etat !== "appel";
    if (fluxMicro) fluxMicro.getAudioTracks().forEach(function (p) { p.enabled = !muet; });
  }

  function poserCamera() {
    ["a-camera", "camera"].forEach(function (id) {
      const b = $(id);
      b.innerHTML = D.icones[camera ? "camera" : "camera_off"];
      b.classList.toggle("eteint", !camera);
      b.title = b.ariaLabel = camera ? T.camera_off : T.camera_on;
      b.setAttribute("aria-pressed", String(camera));
    });
    video.hidden = !camera;
    $("initiales").hidden = camera;
  }

  // Un mot bref là où l'on regarde : la salle d'attente, ou l'écran d'appel.
  let avisMinuteur = null;
  function avis(texte) {
    if (salle.dataset.etat === "attente") { $("etat").textContent = texte; return; }
    $("avis").textContent = texte;
    $("avis").hidden = false;
    clearTimeout(avisMinuteur);
    avisMinuteur = setTimeout(function () { $("avis").hidden = true; }, 4000);
  }

  async function basculerCamera() {
    if (camera) {
      if (fluxCamera) fluxCamera.getTracks().forEach(function (p) { p.stop(); });
      fluxCamera = null;
      camera = false;
      poserCamera();
      return;
    }
    try {
      // L'image prend la forme de l'écran : paysage sur ordinateur, portrait sur téléphone.
      const debout = window.matchMedia("(orientation: portrait)").matches;
      fluxCamera = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: debout ? 480 : 640 }, height: { ideal: debout ? 640 : 360 } },
      });
    } catch (e) {
      avis(T.camera_refusee);
      return;
    }
    video.srcObject = fluxCamera;
    camera = true;
    poserCamera();
  }

  // ── Le niveau des voix (les ondes, vos initiales) ─────────────────────────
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
    lisseA = lisseA * 0.7 + (muet ? 0 : niveau(analyseA)) * 0.3;
    lisseB = lisseB * 0.7 + niveau(analyseB) * 0.3;
    salle.style.setProperty("--voix-a", lisseA.toFixed(3));
    salle.style.setProperty("--voix-b", lisseB.toFixed(3));
    if (salle.dataset.etat === "appel") $("activite").textContent = lisseB > 0.05 ? T.parle : T.ecoute;
    if (!fini) requestAnimationFrame(animer);
  }

  // ── La voix de BeRing ─────────────────────────────────────────────────────
  function jouer(octets) {
    if (audio.state === "suspended") audio.resume();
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

  // ── Les messages (panneau) : un message s'affiche ENTIER, une fois dit ────
  // Le texte de BeRing arrive plus vite que sa voix ne se joue : on attend qu'il l'ait dit.
  let dits = [];                           // les messages finis que la voix n'a pas encore dits

  function afficher(qui, texte, ecrit) {
    const vide = fil.querySelector(".vide");
    if (vide) vide.remove();
    const p = document.createElement("p");
    p.className = qui + (ecrit ? " ecrit" : "");
    const b = document.createElement("b");
    b.textContent = qui === "membre" ? T.vous : "BeRing";
    const corps = document.createElement("span");
    corps.textContent = texte;
    p.append(b, corps);
    fil.appendChild(p);
    fil.scrollTop = fil.scrollHeight;
  }
  function afficherDits() {                // tout de suite : l'autre a pris la parole
    dits.forEach(function (d) { clearTimeout(d.attente); afficher(d.qui, d.texte); });
    dits = [];
  }
  function finirMessage() {
    const texte = enTrain.texte.trim(), qui = enTrain.qui;
    enTrain = { qui: null, texte: "" };
    if (!texte) return;
    const reste = qui === "bering" && audio && enCours.length ? prochain - audio.currentTime : 0;
    if (reste <= 0) { afficherDits(); afficher(qui, texte); return; }
    const d = { qui: qui, texte: texte };
    d.attente = setTimeout(function () {
      dits = dits.filter(function (x) { return x !== d; });
      afficher(qui, texte);
    }, reste * 1000);
    dits.push(d);
  }
  function entendre(qui, morceau, ecrit) {
    if (ecrit) { finirMessage(); afficherDits(); afficher(qui, morceau, true); return; }
    if (qui !== enTrain.qui) finirMessage();
    enTrain.qui = qui;
    enTrain.texte += morceau;
  }

  function poserParties(n) {
    parties.forEach(function (li) {
      const k = Number(li.dataset.n);
      li.classList.toggle("active", k === n);
      li.classList.toggle("faite", k < n);
    });
  }

  function duree() {
    const s = Math.floor((Date.now() - debut) / 1000);
    return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
  }

  // ── L'appel ───────────────────────────────────────────────────────────────
  async function commencer() {
    entrer.disabled = choix.disabled = true;   // la langue est choisie
    // Le son se crée DANS le clic, avant toute attente : Safari (iPhone, Mac)
    // laisse sinon le contexte « suspendu », et l'on n'entend jamais BeRing.
    if (!audio || audio.state === "closed") audio = new (window.AudioContext || window.webkitAudioContext)();
    const reveil = audio.resume();
    try {
      fluxMicro = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (e) {
      entrer.disabled = choix.disabled = false;
      $("etat").textContent = T.micro;
      return;
    }
    try { await reveil; } catch (e) { /* relancé plus bas, au premier son */ }
    await audio.audioWorklet.addModule("/salle-micro.js");
    const source = audio.createMediaStreamSource(fluxMicro);
    analyseA = audio.createAnalyser();
    analyseA.fftSize = 1024;
    const micro = new AudioWorkletNode(audio, "micro-bering");
    source.connect(analyseA);
    source.connect(micro);
    // Un nœud qui n'aboutit nulle part peut être endormi : on le relie, à volume nul.
    const nul = audio.createGain();
    nul.gain.value = 0;
    micro.connect(nul);
    nul.connect(audio.destination);
    sortieB = audio.createGain();
    analyseB = audio.createAnalyser();
    analyseB.fftSize = 1024;
    sortieB.connect(analyseB);
    analyseB.connect(audio.destination);

    // La salle d'attente devient l'appel : votre vignette part en bas à droite.
    $("place-moi").appendChild($("moi"));
    $("attente").hidden = true;
    $("appel").hidden = false;
    salle.dataset.etat = "connexion";
    poserMicro();
    requestAnimationFrame(animer);

    const adresse = (location.protocol === "https:" ? "wss://" : "ws://") + location.host
      + location.pathname.replace(/\/$/, "") + "/ws"
      + (choisie ? "?langue=" + choisie : "");
    ws = new WebSocket(adresse);
    ws.binaryType = "arraybuffer";
    micro.port.onmessage = function (ev) {
      if (!muet && ws && ws.readyState === WebSocket.OPEN && salle.dataset.etat === "appel") ws.send(ev.data);
    };
    ws.onmessage = function (ev) {
      if (typeof ev.data !== "string") { jouer(ev.data); return; }
      const m = JSON.parse(ev.data);
      if (m.t === "pret") {
        salle.dataset.etat = "appel";
        debut = Date.now();
        minuteur = setInterval(function () { $("minuteur").textContent = duree(); }, 1000);
        poserMicro();
        poserParties(m.partie || 1);
      } else if (m.t === "partie") {
        finirMessage();
        poserParties(m.n);
      } else if (m.t === "texte") {
        entendre(m.qui, m.texte, m.ecrit);
      } else if (m.t === "tour") {
        finirMessage();
      } else if (m.t === "interrompu") {
        couper();
        finirMessage();
        afficherDits();
      } else if (m.t === "fin") {
        finir(T["fin_" + m.raison] || T.fin_termine, false, m.raison === "raccroche");
      }
    };
    ws.onclose = function () { if (!fini && !cloture) finir(T.coupe, true); };
  }

  // L'appel est fini, mais la voix arrive plus vite qu'elle ne se joue : l'écran de fin
  // attend la dernière phrase. Raccroché par la personne : silence tout de suite.
  function finir(message, reprendre, net) {
    if (fini || cloture) return;
    if (net) { couper(); terminer(message, reprendre); return; }
    const reste = audio && enCours.length ? Math.max(0, prochain - audio.currentTime) : 0;
    cloture = {
      message: message,
      attente: setTimeout(function () { terminer(message, reprendre); }, reste * 1000 + 300),
    };
  }

  function terminer(message, reprendre) {
    if (fini) return;
    fini = true;
    clearInterval(minuteur);
    [fluxMicro, fluxCamera].forEach(function (f) {
      if (f) f.getTracks().forEach(function (p) { p.stop(); });
    });
    couper();                              // plus un mot une fois l'écran de fin affiché
    dits.forEach(function (d) { clearTimeout(d.attente); });
    if (audio) audio.close();
    if (ws && ws.readyState === WebSocket.OPEN) ws.close();
    salle.style.setProperty("--voix-a", "0");
    salle.style.setProperty("--voix-b", "0");
    salle.dataset.etat = "fin";
    $("attente").hidden = true;
    $("appel").hidden = true;
    $("fin").hidden = false;
    $("fin-texte").textContent = message;
    $("fin-duree").textContent = debut ? T.duree + " : " + duree() : "";
    $("reprendre").hidden = !reprendre;
  }

  // ── Les boutons ───────────────────────────────────────────────────────────
  entrer.addEventListener("click", function () { if (!fini) commencer(); });
  ["a-micro", "micro"].forEach(function (id) {
    $(id).addEventListener("click", function () { muet = !muet; poserMicro(); });
  });
  ["a-camera", "camera"].forEach(function (id) { $(id).addEventListener("click", basculerCamera); });
  function panneau(ouvert) {
    $("panneau").hidden = !ouvert;
    $("bulle").classList.toggle("actif", ouvert);
    $("bulle").setAttribute("aria-pressed", String(ouvert));
    if (ouvert) { fil.scrollTop = fil.scrollHeight; $("message").focus(); }
  }
  $("bulle").addEventListener("click", function () { panneau($("panneau").hidden); });
  $("fermer").addEventListener("click", function () { panneau(false); });
  $("ecrire").addEventListener("submit", function (ev) {
    ev.preventDefault();
    const texte = $("message").value.trim();
    if (!texte || !ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ t: "ecrit", texte: texte.slice(0, 500) }));
    $("message").value = "";
  });
  $("raccrocher").addEventListener("click", function () {
    $("raccrocher").disabled = true;
    couper();
    if (cloture) { clearTimeout(cloture.attente); terminer(cloture.message); }
    else if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ t: "raccrocher" }));
    else terminer(T.fin_raccroche);
  });
  $("reprendre").addEventListener("click", function () { location.reload(); });

  poserMicro();
  poserCamera();
})();
