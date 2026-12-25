/** Two short notes. A browser stays silent until someone has clicked on the page. */
export function ring() {
  try {
    const audio = new AudioContext();
    [660, 880].forEach((pitch, i) => {
      const tone = audio.createOscillator();
      const volume = audio.createGain();
      const start = audio.currentTime + i * 0.18;
      tone.frequency.value = pitch;
      volume.gain.setValueAtTime(0.25, start);
      volume.gain.exponentialRampToValueAtTime(0.001, start + 0.3);
      tone.connect(volume).connect(audio.destination);
      tone.start(start);
      tone.stop(start + 0.3);
    });
    setTimeout(() => void audio.close(), 1000);
  } catch {
    /* no sound here: the order is still on the screen and in the tab's title */
  }
}
