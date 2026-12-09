/* Le micro de la salle d'appel (AudioWorklet) : ramène le son au rythme que
   Gemini attend (PCM 16 bits, mono, 16 kHz) et l'envoie par morceaux de 40 ms
   (25 trames par seconde : sous le plafond du serveur, 40). */

const CIBLE = 16000;
const MORCEAU = 640;                      // 40 ms à 16 kHz

class Micro extends AudioWorkletProcessor {
  constructor() {
    super();
    this.pas = sampleRate / CIBLE;        // `sampleRate` : celui du contexte audio
    this.position = 0;                    // où l'on en est dans l'entrée, en échantillons
    this.precedent = 0;
    this.sortie = new Int16Array(MORCEAU);
    this.n = 0;
  }

  process(entrees) {
    const canal = entrees[0] && entrees[0][0];
    if (!canal) return true;
    // Interpolation linéaire entre deux échantillons : assez pour la voix.
    while (this.position < canal.length) {
      const i = Math.floor(this.position);
      const f = this.position - i;
      const avant = i === 0 ? this.precedent : canal[i - 1];
      const x = avant + (canal[i] - avant) * f;
      const borne = Math.max(-1, Math.min(1, x));
      this.sortie[this.n++] = borne < 0 ? borne * 0x8000 : borne * 0x7fff;
      if (this.n === MORCEAU) {
        this.port.postMessage(this.sortie.buffer, [this.sortie.buffer]);
        this.sortie = new Int16Array(MORCEAU);
        this.n = 0;
      }
      this.position += this.pas;
    }
    this.position -= canal.length;
    this.precedent = canal[canal.length - 1];
    return true;
  }
}

registerProcessor("micro-bering", Micro);
