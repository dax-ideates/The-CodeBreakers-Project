import { useEffect, useRef, useState } from 'react';
import { BookOpen, ChevronDown, FileText, Link2, Search, X } from 'lucide-react';

const clauses = {
  '4.1': {
    title: 'Standard notice',
    text: 'The Member must give written notice at least 30 calendar days before the next renewal date. If the deadline is missed, this Agreement renews for one month.',
  },
  '4.2': {
    title: 'Monthly fee increases',
    text: 'If the monthly fee increases, the Member may cancel by giving written notice within 14 calendar days after receiving the fee-change notice. Section 4.1 does not apply to this cancellation.',
  },
};

type ClauseId = keyof typeof clauses;

const questions: { question: string; answer: string; clause?: ClauseId }[] = [
  {
    question: 'How much notice do I need to give?',
    answer: 'Give written notice at least 30 calendar days before your next renewal date. Miss that deadline and the agreement renews for one month.',
    clause: '4.1',
  },
  {
    question: 'What if the monthly fee goes up?',
    answer: 'If the fee increases, you have 14 calendar days from when you receive the fee-change notice to cancel in writing. The usual 30-day rule doesn’t apply.',
    clause: '4.2',
  },
  {
    question: 'Can I pause my membership?',
    answer: 'I couldn’t answer that from the retrieved excerpts. These clauses cover cancellation and fee increases. They don’t say whether you can pause your membership.',
  },
];

export function SampleAgreement() {
  const [selected, setSelected] = useState(0);
  const [expanded, setExpanded] = useState(false);
  const citation = useRef<HTMLButtonElement>(null);
  const excerpt = useRef<HTMLHeadingElement>(null);
  const { answer, clause } = questions[selected];

  useEffect(() => {
    if (expanded) excerpt.current?.focus();
  }, [expanded]);

  function chooseQuestion(index: number) {
    if (index === selected) return;
    setSelected(index);
    setExpanded(false);
  }

  function closeExcerpt() {
    setExpanded(false);
    citation.current?.focus();
  }

  return (
    <div className="sample-demo">
      <div className="sample-demo-header">
        <span className="story-icon"><FileText size={21} aria-hidden="true" /></span>
        <div><h3>Juniper Studio Membership Agreement</h3><p>Fictional agreement · Prewritten answers</p></div>
      </div>
      <div className="sample-columns">
        <div className="sample-conversation">
          <h4 id="sample-questions">Choose a sample question</h4>
          <div className="sample-questions" role="group" aria-labelledby="sample-questions">
            {questions.map(({ question }, index) => (
              <button key={question} type="button" aria-pressed={selected === index}
                onClick={() => chooseQuestion(index)}>
                <span>{question}</span><ChevronDown size={15} aria-hidden="true" />
              </button>
            ))}
          </div>
          <div className="sample-answer" data-supported={Boolean(clause)} aria-live="polite" aria-atomic="true">
            <div key={selected} className="sample-answer-text">
              <h4>{clause ? 'In plain language' : 'No answer in the excerpts'}</h4>
              <p>{answer}</p>
            </div>
          </div>
          {clause && (
            <button className="sample-citation" type="button" ref={citation}
              aria-expanded={expanded} aria-controls="sample-source-content"
              onClick={() => expanded ? closeExcerpt() : setExpanded(true)}>
              <Link2 size={16} aria-hidden="true" /> Section {clause} · Page 2
              <ChevronDown size={15} aria-hidden="true" />
            </button>
          )}
        </div>
        <section className="sample-source" aria-labelledby="sample-source-heading">
          <h4 id="sample-source-heading"><BookOpen size={17} aria-hidden="true" /> Source excerpt</h4>
          {(!expanded || !clause) && (
            <div className="sample-source-empty">
              <Search size={25} aria-hidden="true" />
              <p>{clause ? 'Open the citation to read the clause alongside the answer.' : 'The example has no supporting passage to cite.'}</p>
            </div>
          )}
          <div id="sample-source-content" className="sample-document" hidden={!expanded || !clause}>
            <div className="sample-document-top">
              <span>Agreement excerpt · Page 2</span>
              <button type="button" aria-label="Close source excerpt" onClick={closeExcerpt}><X size={17} aria-hidden="true" /></button>
            </div>
            <h5 ref={excerpt} tabIndex={-1}>4. Ending your membership</h5>
            {(Object.entries(clauses) as [ClauseId, (typeof clauses)[ClauseId]][]).map(([id, section]) => (
              <blockquote key={id} className="sample-clause" data-cited={id === clause}>
                <div><strong>{id} {section.title}</strong>{id === clause && <span>Cited section</span>}</div>
                <p>{section.text}</p>
              </blockquote>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
