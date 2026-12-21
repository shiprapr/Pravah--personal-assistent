import { useEffect, useRef } from 'react';
import { useAgent, useSessionContext, useSessionMessages } from '@livekit/components-react';
import type { ReceivedMessage } from '@livekit/components-core';
import { ControlBar } from './ControlBar';

const STATE_TEXT: Record<string, string> = {
  connecting: 'Connecting…',
  'pre-connect-buffering': 'Listening… (Pravah is joining)',
  initializing: 'Pravah is waking up…',
  idle: 'Ready',
  listening: 'Listening',
  thinking: 'Thinking…',
  speaking: 'Speaking',
};

const textOf = (m: ReceivedMessage) => ('message' in m ? m.message : '');

/** The in-call screen: status caption under the ball, transcript, control bar. */
export function SessionView({ chatOpen, onChatOpenChange }: { chatOpen: boolean; onChatOpenChange: (o: boolean) => void }) {
  const session = useSessionContext();
  const agent = useAgent();
  const { messages, send } = useSessionMessages(session);

  const lastAgent = [...messages].reverse().find((m) => m.from && !m.from.isLocal);
  const noMessagesYet = messages.length === 0;

  return (
    <section className={chatOpen ? 'session chat-open' : 'session'}>
      {!chatOpen && (
        <div className="caption">
          <span className={`state ${agent.state}`}>{STATE_TEXT[agent.state] ?? ''}</span>
          {noMessagesYet ? (
            <p className="hint">{agent.isConnected ? 'Pravah is listening. Ask it anything.' : 'Waiting for Pravah to join…'}</p>
          ) : (
            lastAgent && <p className="last-line">{textOf(lastAgent)}</p>
          )}
        </div>
      )}
      {chatOpen && <Transcript messages={messages} />}
      <ControlBar
        chatOpen={chatOpen}
        onChatOpenChange={onChatOpenChange}
        onSend={async (text) => {
          await send(text);
        }}
      />
    </section>
  );
}

function Transcript({ messages }: { messages: ReceivedMessage[] }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // braces matter: newer Chrome returns a Promise from scrollIntoView, and React would
    // treat a returned value as the effect's cleanup function and crash
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages]);
  return (
    <div className="transcript glass" aria-label="Conversation transcript">
      {messages.length === 0 && <p className="empty">Say something, or type below.</p>}
      {messages.map((m) => {
        const mine = m.from?.isLocal ?? false;
        return (
          <div key={m.id} className={mine ? 'msg mine' : 'msg pravah'}>
            <span className="who">{mine ? 'You' : 'Pravah'}</span>
            <p>{textOf(m)}</p>
          </div>
        );
      })}
      <div ref={end} />
    </div>
  );
}
