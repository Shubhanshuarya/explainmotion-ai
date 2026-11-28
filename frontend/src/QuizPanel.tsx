import { useEffect, useState } from 'react';
import { CircleCheck, Loader2, RotateCcw, Sparkles } from 'lucide-react';
import { generateQuiz } from './api';
import type { Quiz, Storyboard } from './types';

const LETTERS = ['A', 'B', 'C', 'D'];

/**
 * A short multiple-choice quiz (5 to 10 questions) written by GPT from what the lesson teaches.
 * Click an answer to see right or wrong with a simple explanation; the score updates as you go.
 */
export function QuizPanel({
  board,
  initialQuiz = null,
  onResultId,
}: {
  board: Storyboard;
  initialQuiz?: Quiz | null;
  onResultId?: (resultId: string) => void;
}) {
  const [quiz, setQuiz] = useState<Quiz | null>(initialQuiz);
  const [count, setCount] = useState(initialQuiz?.questions.length ?? 8);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setQuiz(initialQuiz);
    setAnswers({});
  }, [initialQuiz]);

  async function create() {
    if (quiz && !window.confirm('Replace this quiz with a new one?')) return;
    setBusy(true);
    setError('');
    try {
      const result = await generateQuiz(board, count);
      setQuiz(result.quiz);
      setAnswers({});
      if (result.resultId !== board.resultId) onResultId?.(result.resultId);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not write the quiz.');
    } finally {
      setBusy(false);
    }
  }

  const total = quiz?.questions.length ?? 0;
  const answered = Object.keys(answers).length;
  const correct = quiz ? quiz.questions.filter((q) => answers[q.id] === q.answerIndex).length : 0;
  const finished = total > 0 && answered === total;

  return (
    <div className="f-group">
      <div className="block">
        <div className="block-title">
          <b>Write the quiz</b>
          <span className="pill">GPT · based on your lesson</span>
        </div>
        <div className="row">
          <div>
            <label className="f-label" htmlFor="quiz-count">Questions</label>
            <select id="quiz-count" className="f-select" value={count} onChange={(event) => setCount(Number(event.target.value))}>
              {[5, 6, 7, 8, 9, 10].map((n) => <option key={n} value={n}>{n} questions</option>)}
            </select>
          </div>
          <div style={{ alignSelf: 'flex-end' }}>
            <button className={`btn ${quiz ? 'btn-soft' : 'btn-solid'}`} style={{ height: 44 }} disabled={busy} onClick={create}>
              {busy ? <Loader2 className="spin" size={15} /> : <Sparkles size={15} />}
              {quiz ? 'Write a new quiz' : 'Generate quiz'}
            </button>
          </div>
        </div>
        <p className="note" style={{ marginTop: 12 }}>
          <span>Simple questions with four choices, in the same easy words as the lesson. Each answer comes with a short explanation.</span>
        </p>
        {error && <p className="note note-error" role="alert" style={{ marginTop: 12 }}>{error}</p>}
      </div>

      {quiz && (
        <div className="block">
          <div className="quiz-score" aria-live="polite">
            <div>
              <small>{quiz.title}</small>
              <div><b>{correct}</b> <span style={{ opacity: 0.8 }}>correct of {total}</span></div>
            </div>
            <div className="quiz-bar" aria-hidden="true"><span style={{ width: `${total ? (answered / total) * 100 : 0}%` }} /></div>
            <button className="btn btn-sm btn-ghost" onClick={() => setAnswers({})} disabled={answered === 0}>
              <RotateCcw size={13} /> Try again
            </button>
          </div>

          <div className="quiz-list">
            {quiz.questions.map((q, index) => {
              const picked = answers[q.id];
              const done = picked !== undefined;
              return (
                <div className="quiz-card" key={q.id}>
                  <div className="q"><span className="n">{index + 1}</span><span>{q.question}</span></div>
                  <div className="quiz-options" role="group" aria-label={`Question ${index + 1}`}>
                    {q.options.map((option, i) => {
                      const state = !done ? '' : i === q.answerIndex ? 'right' : i === picked ? 'wrong' : 'dim';
                      return (
                        <button
                          key={option}
                          className={`quiz-option ${state}`}
                          disabled={done}
                          onClick={() => setAnswers((current) => ({ ...current, [q.id]: i }))}
                        >
                          <span className="key">{LETTERS[i]}</span>
                          <span>{option}</span>
                        </button>
                      );
                    })}
                  </div>
                  {done && (
                    <p className="quiz-why">
                      <b>{picked === q.answerIndex ? 'Correct! ' : `Not quite. The answer is ${LETTERS[q.answerIndex]}. `}</b>
                      {q.explanation}
                    </p>
                  )}
                </div>
              );
            })}
          </div>

          {finished && (
            <p className={`note ${correct >= Math.ceil(total * 0.7) ? 'note-ok' : 'note-warn'}`} style={{ marginTop: 14 }}>
              <CircleCheck size={15} />
              <span>
                <b>You got {correct} out of {total}.</b>{' '}
                {correct === total ? 'Perfect score!' : correct >= Math.ceil(total * 0.7) ? 'Great job, you understood the lesson well.' : 'Watch the explainer video again, then try the quiz once more.'}
              </span>
            </p>
          )}
        </div>
      )}
    </div>
  );
}
