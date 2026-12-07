import json
from unittest.mock import patch
from django.test import SimpleTestCase
from .ai import relevant_evidence, generate, ModelFailure
from .test_semantic import SemanticTests, unit
from .semantic import retrieve


class RelevanceTests(SimpleTestCase):
    def test_split_project_name_finds_compound_without_model(self):
        record={'id':'a','text':'Push all selfpay changes to main.','sender':'A','chat__name':'Team'}
        with patch('relay.ai.local_json') as model:
            result=generate('self pay project',[record],'self pay project',strict=True)
        self.assertTrue(result['grounded'])
        model.assert_not_called()

    def test_meeting_finds_call_without_inventing_decisions(self):
        record={'id':'a','text':'Our 2.30 call will start at 3 pm for today','sender':'A','chat__name':'Team'}
        with patch('relay.ai.local_json') as model:
            result=generate('meeting',[record],'meeting',strict=True)
        self.assertTrue(result['grounded'])
        self.assertEqual(result['results'][0]['text'],record['text'])
        model.assert_not_called()

    def test_call_alias_does_not_match_called(self):
        from .query_matching import topic_matches
        self.assertFalse(topic_matches(['meeting'],'A project called NimbusMart'))

    def test_bare_project_name_returns_exact_messages_without_model_veto(self):
        record={'id':'a','text':'Please review the SIH project statement.','sender':'A','chat__name':'Team'}
        with patch('relay.ai.local_json') as model:
            result=generate('sih',[record],'sih',strict=True)
        self.assertTrue(result['grounded'])
        self.assertEqual(result['results'][0]['text'],record['text'])
        model.assert_not_called()

    def test_acronym_does_not_match_inside_other_words(self):
        record,response=self.review('unrelated','This is a different project.')
        with patch('relay.ai.local_json',return_value=response):
            result=generate('sih',[record],'sih',strict=True)
        self.assertFalse(result['grounded'])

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
        with patch('relay.answer_synthesis.call',return_value={'relevance':'related','claims':[]}):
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
    def test_split_compound_retrieval_survives_low_similarity(self):
        message=self.create(self.chat,'Push all selfpay changes to main.')
        self.encoder.side_effect=lambda texts: [unit(1) if text.startswith('task:') else unit(0) for text in texts]
        result=retrieve('self pay project',self.messages,require_relevance=True)
        self.assertEqual([r['id'] for r in result],[message.pk])

    def test_meeting_retrieves_call_even_with_low_semantic_score(self):
        message=self.create(self.chat,'But join 1 pm call we will discuss about the new task in it')
        self.encoder.side_effect=lambda texts: [unit(1) if text.startswith('task:') else unit(0) for text in texts]
        result=retrieve('meeting',self.messages,require_relevance=True)
        self.assertEqual([r['id'] for r in result],[message.pk])

    def test_exact_acronym_survives_low_embedding_score(self):
        message=self.create(self.chat,'SIH project statement attached')
        self.encoder.side_effect=lambda texts: [unit(1) if text.startswith('task:') else unit(0) for text in texts]
        result=retrieve('sih',self.messages,require_relevance=True)
        self.assertEqual([r['id'] for r in result],[message.pk])

    def test_zero_similarity_has_no_best_match_fallback(self):
        self.encoder.side_effect=lambda texts: [unit(1) if text.startswith('task:') else unit(0) for text in texts]
        self.assertEqual(retrieve('unrelated query',self.messages,require_relevance=True),[])
