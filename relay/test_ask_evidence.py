import json
from unittest.mock import patch
from django.test import SimpleTestCase, TestCase
from .ai import generate
from .semantic import with_context, retrieve
from . import test_semantic as fixtures


class RetrievalEvidenceTests(TestCase):
    setUp=fixtures.SemanticTests.setUp
    create=fixtures.SemanticTests.create

    def test_followup_hours_later_remains_scoped(self):
        from datetime import timedelta
        anchor=self.messages.first()
        later=self.create(self.chat,'The tickets are cancelled now.')
        later.timestamp=anchor.timestamp+timedelta(hours=4)
        later.save()
        record={'id':anchor.pk,'text':anchor.text,'sender':anchor.sender,'chat_id':self.chat.pk,'chat__name':self.chat.name,'timestamp':anchor.timestamp}
        result=with_context([record],self.messages)
        self.assertIn(later.pk,{row['id'] for row in result})
        self.assertEqual([r['id'] for r in with_context([record],self.messages.filter(pk=anchor.pk))],[anchor.pk])

    def test_exact_project_name_helps_semantic_ranking(self):
        target=self.create(self.chat,'Selfpay deployment is pending')
        for i in range(15):self.create(self.chat,f'Unrelated lunch discussion {i}')
        from .semantic import index_pending
        while index_pending(self.messages,'test-v1'):pass
        result=retrieve('Selfpay deployment?',self.messages)
        self.assertEqual(result[0]['id'],target.pk)

    def test_context_preserves_owner_and_project_scope(self):
        anchor=self.messages.first()
        followup=self.create(self.chat,'Correction: Tuesday, not Monday.')
        followup.source_line=anchor.source_line+1
        followup.save(update_fields=['source_line'])
        record={'id':anchor.pk,'text':anchor.text,'timestamp':anchor.timestamp,'chat_id':self.chat.pk,'sender':anchor.sender,'chat__name':self.chat.name}
        context=with_context([record],self.messages)
        self.assertIn(followup.pk,{r['id'] for r in context})
        self.assertNotIn(self.foreign.pk,{r['chat_id'] for r in context})
        scoped=with_context([record],self.messages.filter(pk=anchor.pk))
        self.assertEqual([r['id'] for r in scoped],[anchor.pk])
