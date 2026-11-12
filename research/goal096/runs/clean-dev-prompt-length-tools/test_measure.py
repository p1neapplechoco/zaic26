"""Fictional pure controls only; never executes main or HTTP/tokenization."""
import importlib.util
from pathlib import Path
import unittest

P=Path(__file__).with_name('measure.py')
S=importlib.util.spec_from_file_location('measure',P);M=importlib.util.module_from_spec(S);S.loader.exec_module(M)


class LengthControls(unittest.TestCase):
    def request(self):return {'model':'fictional','messages':[{'role':'user','content':'fictional '*2000}],
        'extra_body':{'chat_template_kwargs':{'enable_thinking':True},'top_k':64,'skip_special_tokens':False},'max_tokens':4096}
    def result(self):return {'count':3,'tokens':[101,202,303],'max_model_len':32768}

    def test_original_messages_and_template_kwargs_are_preserved(self):
        request=self.request();payload=M.tokenize_body(request)
        self.assertEqual(payload,{'model':'fictional','messages':request['messages'],'add_generation_prompt':True,
            'add_special_tokens':False,'chat_template_kwargs':{'enable_thinking':True}})
        self.assertEqual(len(payload['messages'][0]['content']),20000)
        self.assertNotIn('max_tokens',payload);self.assertNotIn('response_format',payload)

    def test_direct_canary_kwargs_supported_without_coercing_thinking(self):
        request=self.request();request['chat_template_kwargs']={'enable_thinking':False};del request['extra_body']
        self.assertIs(M.tokenize_body(request)['chat_template_kwargs']['enable_thinking'],False)

    def test_ambiguous_or_prompt_changing_fields_fail_closed(self):
        for key,value in [('tools',[]),('chat_template','fictional'),('truncate_prompt_tokens',8192)]:
            request=self.request();request[key]=value
            with self.assertRaises(ValueError):M.tokenize_body(request)
        request=self.request();request['chat_template_kwargs']={'enable_thinking':True}
        with self.assertRaises(ValueError):M.tokenize_body(request)

    def test_calibration_requires_identical_ids_not_counts(self):
        self.assertEqual(M.validate_tokens(self.result(),[101,202,303])['prompt_tokens'],3)
        with self.assertRaises(ValueError):M.validate_tokens(self.result(),[303,202,101])

    def test_missing_empty_bool_or_count_mismatch_ids_fail(self):
        for patch in ({'tokens':None},{'tokens':[],'count':0},{'tokens':[True,202,303]},{'count':4}, {'max_model_len':True}):
            result=self.result();result.update(patch)
            with self.assertRaises(ValueError):M.validate_tokens(result)

    def test_above_8k_16k_is_reported_without_truncation(self):
        result={'count':17000,'tokens':list(range(17000)),'max_model_len':18000}
        info=M.validate_tokens(result,requested_completion=4096)
        self.assertTrue(info['above_8192']);self.assertTrue(info['above_16384'])
        self.assertFalse(info['requested_full_budget_fits']);self.assertEqual(info['prompt_tokens'],17000)
        self.assertEqual(info['requested_completion_tokens'],4096)

    def test_loopback_exact_tokenize_path_only(self):
        for host in ('127.0.0.1','localhost','[::1]'):M.validate_endpoint('http://'+host+':8000/tokenize')
        for endpoint in ('http://example.org/tokenize','http://127.0.0.1/v1/chat/completions',
                'http://x@127.0.0.1/tokenize','http://127.0.0.1/tokenize?q=x','https://127.0.0.1/tokenize'):
            with self.assertRaises(ValueError):M.validate_endpoint(endpoint)

    def test_redirects_are_rejected_without_network(self):
        with self.assertRaises(RuntimeError):M.NoRedirect().redirect_request(None,None)


if __name__=='__main__':unittest.main()
