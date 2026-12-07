from unittest.mock import patch
from django.test import SimpleTestCase
from .ai import generate, ModelFailure


class SynthesisTests(SimpleTestCase):
    def row(self, text, context=False):
        return {'id':str(len(text)), 'text':text, 'sender':'Alex', 'chat__name':'Team', 'timestamp':'2026-12-07T10:00:00Z', 'context_only':context}

    def run_answer(self, question, rows, text, ids=None, supported=True):
        ids=ids or list(range(1,len(rows)+1))
        draft={'relevance':'related','claims':[{'text':text,'evidence':[{'source':i,'quote':rows[i-1]['text'][:1200]} for i in ids]}]}
        with patch('relay.answer_synthesis.call',side_effect=[draft,{'supported':[supported]}]) as call:
            result=generate(question,rows,question,strict=True)
        return result,call

    def test_explicit_reschedule_answers_with_both_sources(self):
        rows=[self.row('Meeting at 2.30 pm today.'),self.row('Our 2.30 call will start at 3 pm for today',True)]
        result,_=self.run_answer('What time is the meeting?',rows,'The meeting was moved from 2.30 pm to 3 pm for today.')
        self.assertEqual(result['answer_mode'],'verified_answer')
        self.assertIn('[1] [2]',result['answer'])
        self.assertEqual(len(result['results']),2)

    def test_completion_requires_request_and_followup(self):
        rows=[self.row('Please pay INR 500 to Alex.'),self.row('Paid INR 500 to Alex.',True)]
        result,_=self.run_answer('Was Alex paid?',rows,'The messages confirm INR 500 was paid to Alex.')
        self.assertTrue(result['grounded'])

    def test_request_does_not_prove_completion(self):
        rows=[self.row('You extracted all the data right?')]
        result,_=self.run_answer('Is extraction complete?',rows,'Extraction is complete and approved.',supported=False)
        self.assertFalse(result['grounded'])
        self.assertNotIn('complete and approved',result['answer'])

    def test_invented_amount_rejected_before_review(self):
        result,call=self.run_answer('How much was paid?',[self.row('Paid INR 500.')],'INR 900 was paid.')
        self.assertFalse(result['grounded'])
        self.assertEqual(call.call_count,1)

    def test_subset_of_source_numbers_is_allowed(self):
        result,_=self.run_answer('How much was paid?',[self.row('Invoice INR 900; paid INR 500.')],'INR 500 was paid.')
        self.assertTrue(result['grounded'])

    def test_ambiguous_followup_alone_is_rejected(self):
        result,_=self.run_answer('Was the invoice paid?',[self.row('Invoice pending.'),self.row('Done',True)],'The invoice was paid.',ids=[2])
        self.assertFalse(result['grounded'])

    def test_conflict_is_retained_with_both_sources(self):
        rows=[self.row('Refund paid.'),self.row('Refund still unpaid.')]
        result,_=self.run_answer('Was the refund paid?',rows,'The messages conflict: one says paid and another says unpaid.')
        self.assertTrue(result['grounded'])
        self.assertEqual(len(result['results']),2)

    def test_wrong_person_and_omitted_update_are_rejected_by_review(self):
        rows=[self.row('Alex paid INR 500.'),self.row('Sam has not paid.')]
        result,_=self.run_answer('Has Sam paid?',rows,'Sam paid INR 500.',ids=[1],supported=False)
        self.assertFalse(result['grounded'])

    def test_missing_evidence_and_malformed_review(self):
        rows=[self.row('Hello')]
        with patch('relay.answer_synthesis.call',return_value={'relevance':'unrelated','claims':[]}):
            self.assertEqual(generate('What is the deadline?',rows,'What is the deadline?',strict=True)['answer_mode'],'no_relevant_messages')
        draft={'relevance':'related','claims':[{'text':'Hello','evidence':[{'source':1,'quote':'Hello'}]}]}
        with patch('relay.answer_synthesis.call',side_effect=[draft,{'supported':['true']}]), self.assertRaises(ModelFailure):
            generate('What was said?',rows,'What was said?',strict=True)

    def test_long_source_preserves_excerpt_offsets(self):
        row=self.row('Refund remains pending. '*80); row['excerpt_start']=10
        result,_=self.run_answer('Refund status?',[row],'The refund remains pending.')
        self.assertEqual(result['results'][0]['excerpt_end'],1210)

    def test_hindi_evidence_can_support_english_claim(self):
        result,_=self.run_answer('Was payment made?',[self.row('INR 500 ka payment ho gaya.')],'Payment of INR 500 was made.')
        self.assertTrue(result['grounded'])

    def test_invented_quote_is_error(self):
        with patch('relay.answer_synthesis.call',return_value={'relevance':'related','claims':[{'text':'Paid','evidence':[{'source':1,'quote':'Paid'}]}]}),self.assertRaises(ModelFailure):
            generate('Was it paid?',[self.row('Pending')],'Was it paid?',strict=True)
