import json
from unittest.mock import patch
from django.test import SimpleTestCase
from .ai import relevant_evidence, generate, ModelFailure
from .test_semantic import SemanticTests, unit
from .semantic import retrieve


class RelevanceTests(SimpleTestCase):
    def review(self, verdict, text, context=False):
        record={'id':'a','text':text,'sender':'A','chat__name':'Team','context_only':context}
        response={'done':True,'message':{'content':json.dumps({'checks':[{'source':1,'verdict':verdict,'evidence':text if verdict != 'unrelated' else ''}]})}}
        return record,response

    def test_trip_rejects_real_but_unrelated_quote(self):
        record,response=self.review('unrelated','Who is working on this project?')
        with patch('relay.ai.local_json',return_value=response), patch('relay.ai.urllib.request.build_opener') as generator:
            result=generate('trip',[record],'trip',strict=True)
        self.assertEqual(result['answer_mode'],'no_relevant_messages')
        self.assertEqual(result['results'],[])
        generator.assert_not_called()

    def test_related_question_is_not_confirmation(self):
        record,response=self.review('related','Did you book the train?')
        with patch('relay.ai.local_json',return_value=response):
            result=generate('Are tickets booked?',[record],'Are tickets booked?',strict=True)
        self.assertEqual(result['answer_mode'],'insufficient_evidence')
        self.assertFalse(result['grounded'])

    def test_multilingual_evidence_does_not_require_keyword_match(self):
        record,response=self.review('answers','कल गोवा जाएंगे।')
        with patch('relay.ai.local_json',return_value=response):
            accepted,_=relevant_evidence('trip',[record])
        self.assertEqual(accepted,[record])

    def test_adjacent_generic_reply_cannot_answer_alone(self):
        record,response=self.review('answers','Yes sir',True)
        with patch('relay.ai.local_json',return_value=response):
            accepted,_=relevant_evidence('trip',[record])
        self.assertEqual(accepted,[])

    def test_malformed_review_is_failure_not_missing_evidence(self):
        record,response=self.review('answers','Travel tomorrow')
        response['message']['content']=json.dumps({'checks':[{'source':1,'verdict':'answers','evidence':'Invented'}]})
        with patch('relay.ai.local_json',return_value=response), self.assertRaises(ModelFailure):
            relevant_evidence('trip',[record])


class RetrievalGateTests(SemanticTests):
    def test_zero_similarity_has_no_best_match_fallback(self):
        self.encoder.side_effect=lambda texts: [unit(1) if text.startswith('task:') else unit(0) for text in texts]
        self.assertEqual(retrieve('unrelated query',self.messages,require_relevance=True),[])
