import { useEffect, useRef, useState } from 'react';
import { Track } from 'livekit-client';
import { useSessionContext, useTrackToggle } from '@livekit/components-react';
import { useToast } from './Toasts';
import { ChatIcon, ChevronIcon, EndIcon, MicIcon, MicOffIcon, SendIcon } from './icons';

/**
 * The bottom bar, same controls as the LiveKit starter:
 * mic on/off + mic picker, chat (text input + transcript), end call.
 * Every button is a "bubble" (see .bubble in styles.css).
 */
export function ControlBar({
  chatOpen,
  onChatOpenChange,
  onSend,
}: {
  chatOpen: boolean;
  onChatOpenChange: (o: boolean) => void;
  onSend: (text: string) => Promise<void>;
}) {
  const session = useSessionContext();
  const toast = useToast();
  const mic = useTrackToggle({
    source: Track.Source.Microphone,
    room: session.room,
    onDeviceError: (e) => toast({ title: 'Microphone problem', body: e.message, kind: 'error' }),
  });
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (chatOpen) input.current?.focus();
  }, [chatOpen]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const msg = text.trim();
    if (!msg) return;
    setSending(true);
    try {
      await onSend(msg);
      setText('');
    } catch (err) {
      toast({ title: 'Message not sent', body: String(err), kind: 'error' });
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="controlbar glass" aria-label="Voice assistant controls">
      {chatOpen && (
        <form className="chat-input" onSubmit={submit}>
          <input
            ref={input}
            className="bubble pill field"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Type to Pravah…"
            disabled={sending}
          />
          <button className="bubble icon" type="submit" disabled={sending || !text.trim()} aria-label="Send">
            <SendIcon />
          </button>
        </form>
      )}
      <div className="buttons">
        <div className="mic-group">
          <button
            className={`bubble icon ${mic.enabled ? 'on' : 'off'}`}
            onClick={() => void mic.toggle()}
            disabled={mic.pending}
            aria-pressed={mic.enabled}
            aria-label={mic.enabled ? 'Mute microphone' : 'Unmute microphone'}
          >
            {mic.enabled ? <MicIcon /> : <MicOffIcon />}
          </button>
          <MicPicker />
        </div>
        <button
          className={`bubble icon ${chatOpen ? 'on' : ''}`}
          onClick={() => onChatOpenChange(!chatOpen)}
          aria-pressed={chatOpen}
          aria-label={chatOpen ? 'Hide chat' : 'Show chat and transcript'}
        >
          <ChatIcon />
        </button>
        <button className="bubble pill danger" onClick={() => void session.end()} aria-label="End call">
          <EndIcon />
          <span>End</span>
        </button>
      </div>
    </div>
  );
}

/** Pick which microphone to use (same as the starter's device dropdown). */
function MicPicker() {
  const { room } = useSessionContext();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [mics, setMics] = useState<MediaDeviceInfo[]>([]);
  const [active, setActive] = useState<string | undefined>();

  // list the microphones each time the menu opens (headsets come and go)
  useEffect(() => {
    if (!open) return;
    navigator.mediaDevices
      .enumerateDevices()
      .then((all) => {
        setMics(all.filter((d) => d.kind === 'audioinput' && d.deviceId !== ''));
        setActive(room.getActiveDevice('audioinput'));
      })
      .catch((e) => toast({ title: 'Could not list microphones', body: String(e), kind: 'error' }));
  }, [open, room, toast]);

  const choose = async (id: string) => {
    setOpen(false);
    try {
      await room.switchActiveDevice('audioinput', id);
      setActive(id);
    } catch (e) {
      toast({ title: 'Could not switch microphone', body: String(e), kind: 'error' });
    }
  };

  return (
    <div className="picker">
      <button className="bubble icon tiny" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label="Choose microphone">
        <ChevronIcon />
      </button>
      {open && (
        <ul className="menu glass" role="listbox">
          {mics.length === 0 && <li className="muted">No microphones found</li>}
          {mics.map((d) => (
            <li key={d.deviceId}>
              <button
                role="option"
                aria-selected={d.deviceId === active}
                className={d.deviceId === active ? 'active' : ''}
                onClick={() => void choose(d.deviceId)}
              >
                {d.label || 'Microphone'}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
