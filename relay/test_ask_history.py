from django.test import TestCase
from django.utils import timezone
from unittest.mock import patch
from .models import User, Chat, Message, AskHistory
from .ask_history import save_answer, MISSING


class AskHistoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('history@example.com', 'test-password')
        self.other = User.objects.create_user('other@example.com', 'test-password')
        self.chat = Chat.objects.create(owner=self.user, name='Project team')
        self.rows = [Message.objects.create(chat=self.chat, text=f'Update {i}', sender='Alex', timestamp=timezone.now(), source_line=i, fingerprint=str(i)) for i in range(9)]
        self.client.force_login(self.user)

    def save(self):
        m = self.rows[4]
        return save_answer(self.user, 'What changed?', None, self.chat.pk, self.chat.name, {'answer':'Update 4 [1]', 'grounded':True, 'results':[{'id':str(m.pk),'sender':m.sender,'text':m.text,'timestamp':m.timestamp,'chat_id':str(self.chat.pk),'chat__name':self.chat.name,'citation':1}]})

    def test_history_persists_login_and_is_private(self):
        result = self.save()
        self.client.logout()
        self.assertIn(self.client.get('/api/ask/history/').status_code, (401,403))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get('/api/ask/history/').json()['results'], [])
        self.assertEqual(self.client.delete(f"/api/ask/history/{result['history_id']}/").status_code,404)
        self.client.force_login(self.user)
        self.assertEqual(len(self.client.get('/api/ask/history/').json()['results']),1)
        self.assertEqual(self.client.delete(f"/api/ask/history/{result['history_id']}/").status_code,204)
        self.assertEqual(Message.objects.count(),9)

    def test_deleted_and_changed_sources_are_redacted(self):
        self.save()
        self.rows[4].text='Changed'
        self.rows[4].save()
        result=self.client.get('/api/ask/history/').json()['results'][0]['response']
        self.assertEqual(result['answer_mode'],'sources_unavailable')
        self.assertEqual(result['results'],[])
        self.rows[4].delete()
        self.assertFalse(self.client.get('/api/ask/history/').json()['results'][0]['response']['grounded'])

    def test_context_and_ownership(self):
        url=f'/api/ask/sources/{self.rows[4].pk}/'
        rows=self.client.get(url).json()['results']
        self.assertEqual([r['text'] for r in rows],[f'Update {i}' for i in range(1,8)])
        self.assertTrue(rows[3]['is_focus'])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code,404)

    def test_missing_evidence_saved_from_endpoint(self):
        with patch('relay.ai.retrieve',return_value=[]), patch('relay.ai.translated_question',return_value=('Unknown','English')):
            response=self.client.post('/api/ask/',{'query':'Unknown'},content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.assertIn('No relevant messages',response.json()['answer'])
        self.assertEqual(AskHistory.objects.get().payload['answer_mode'],'no_relevant_messages')

    def test_stale_sources_not_saved_as_valid(self):
        m=self.rows[4]
        result=save_answer(self.user,'Question',None,None,'All chats',{'grounded':True,'answer':'Old text','results':[{'id':str(m.pk),'sender':m.sender,'text':'Old text'}]})
        self.assertFalse(result['grounded'])
        self.assertEqual(result['results'],[])

    def test_history_pagination(self):
        for i in range(21):
            save_answer(self.user,str(i),None,None,'All chats',{'grounded':False,'results':[]})
        page=self.client.get('/api/ask/history/').json()
        self.assertEqual(len(page['results']),20)
        self.assertTrue(page['has_more'])
        self.assertEqual(len(self.client.get('/api/ask/history/?offset=20').json()['results']),1)
        self.assertEqual(self.client.get('/api/ask/history/?offset=-1').status_code,400)
