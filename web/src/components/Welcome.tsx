import { useState } from 'react';
import { useSessionContext } from '@livekit/components-react';
import { useToast } from './Toasts';

/** First screen: the ball floats idle behind this; one big bubble starts the call. */
export function Welcome() {
  const session = useSessionContext();
  const toast = useToast();
  const [starting, setStarting] = useState(false);

  const start = async () => {
    setStarting(true);
    try {
      await session.start(); // fetches /api/token, joins the room, turns the mic on
    } catch (e) {
      toast({
        title: 'Could not start the call',
        body: `${e instanceof Error ? e.message : String(e)}. Is the web server running (uv run src/web_server.py)?`,
        kind: 'error',
      });
    } finally {
      setStarting(false);
    }
  };

  const busy = starting || session.connectionState === 'connecting';
  return (
    <section className="welcome">
      <h1>Pravah</h1>
      <p className="tagline">Your voice assistant, flowing like water. Talk in English, Hindi or Hinglish.</p>
      <button className="bubble pill big" onClick={start} disabled={busy}>
        {busy ? 'Connecting…' : 'Start talking'}
      </button>
      <p className="fine">Uses your microphone. Runs on your own machine with your own keys.</p>
    </section>
  );
}
