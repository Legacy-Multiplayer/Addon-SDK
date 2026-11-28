"""Compiler-backed regression checks; never loads an addon or starts a server."""
from pathlib import Path
import tempfile
import unittest
from generate_lua import generate, lua_type


class CodegenChecks(unittest.TestCase):
    def generate(self, body, overrides=None):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'Fixture.cpp'
            source.write_text('#include "SDK/Plugin.h"\nusing namespace SDK;\nint named(int count) { return count; }\nclass Fixture : public CPlugin { bool OnLoad() override {\n' + body + '\nreturn true; } };\n', encoding='utf-8')
            return generate([source], ['-I' + str(Path(__file__).resolve().parents[1] / 'include')], overrides or {})

    def test_typed_lambdas_and_named_functions(self):
        text, result = self.generate('Function("greet", [](std::optional<std::string> name) { return name.value_or("Player"); }); Function("count", &named);')
        self.assertEqual(result['greet']['parameters'][0]['name'], 'name')
        self.assertEqual(result['greet']['returns'], 'string')
        self.assertEqual(result['count']['returns'], 'integer')
        self.assertIn('---@param name? string|nil', text)
        self.assertNotIn('description', text)

    def test_tuple_and_aliases(self):
        _, result = self.generate('Function("query", [](int64_t id) { return std::make_tuple(id, std::optional<std::string>{}); });')
        self.assertEqual(result['query']['returns'], 'integer, string|nil')

    def test_named_lambda_and_lua_keyword_parameter(self):
        text, result = self.generate('auto callback = [](int end) { return end; }; Function("finish", callback);')
        self.assertEqual(result['finish']['parameters'][0]['name'], 'end_')
        self.assertIn('function finish(end_) end', text)

    def test_raw_registration_requires_override(self):
        with self.assertRaisesRegex(ValueError, 'requires.*override'):
            self.generate('RawFunction("raw", nullptr);')
        _, result = self.generate('RawFunction("raw", nullptr);', {'raw': {'parameters': [], 'returns': 'boolean'}})
        self.assertEqual(result['raw']['returns'], 'boolean')

    def test_event_subscription_is_not_a_lua_function(self):
        _, result = self.generate('Function("hello", []() {}); Event("onPlayerConnect", [](int playerId) {});')
        self.assertEqual(set(result), {'hello'})

    def test_duplicate_registration_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            self.generate('Function("hello", []() {}); Function("hello", []() {});')


if __name__ == '__main__':
    unittest.main()
