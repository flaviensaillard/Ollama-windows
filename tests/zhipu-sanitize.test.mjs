// tests/zhipu-sanitize.test.mjs — assainissement payload z.ai GLM (1214)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  isMessagesIllegalError, sanitizeMessagesForProvider,
  HIST_EMPTY_CONTENT, TOOL_EMPTY_RESULT,
} from '../dist/main/main/llm/thinking.js';

test('isMessagesIllegalError : détecte le400 z.ai', () => {
  assert.equal(isMessagesIllegalError('{"error":{"code":"1214","message":"The messages parameter is illegal. Please check the documentation."}}'), true);
  assert.equal(isMessagesIllegalError('The messages parameter is illegal'), true);
  assert.equal(isMessagesIllegalError('{"error":{"code":"429","message":"rate limit"}}'), false);
  assert.equal(isMessagesIllegalError(''), false);
});

test('sanitize : assistant vide → placeholder + raisonnement retiré', () => {
  const { messages, changed } = sanitizeMessagesForProvider([
    { role: 'system', content: 'S' },
    { role: 'user', content: 'U' },
    { role: 'assistant', content: '', reasoning_content: 'pense...', tool_calls: [{ id: 'a', type: 'function', function: { name: 't', arguments: '{"x":1}' } }] },
    { role: 'tool', tool_call_id: 'a', content: 'ok' },
  ]);
  assert.equal(changed, true);
  const asst = messages[2];
  assert.equal(asst.content, HIST_EMPTY_CONTENT);
  assert.equal('reasoning_content' in asst, false);
  assert.equal(asst.tool_calls[0].function.arguments, '{"x":1}');
});

test('sanitize : tool result vide → placeholder ; arguments objet → chaîne', () => {
  const { messages, changed } = sanitizeMessagesForProvider([
    { role: 'user', content: 'U' },
    { role: 'assistant', content: 'x', tool_calls: [{ id: 'b', function: { name: 'f', arguments: { y: 2 } } }] },
    { role: 'tool', tool_call_id: 'b', content: '  ' },
  ]);
  assert.equal(changed, true);
  assert.equal(messages[2].content, TOOL_EMPTY_RESULT);
  assert.equal(messages[1].tool_calls[0].function.arguments, '{"y":2}');
  assert.equal(messages[1].tool_calls[0].type, 'function');
});

test('sanitize : sans message user → user synthétique injecté après system', () => {
  const { messages, changed } = sanitizeMessagesForProvider([
    { role: 'system', content: 'S' },
    { role: 'assistant', content: 'hello' },
  ]);
  assert.equal(changed, true);
  assert.equal(messages[1].role, 'user');
  assert.ok(messages.some((m) => m.role === 'user'));
});

test('sanitize : payload déjà propre → changed=false', () => {
  const { changed } = sanitizeMessagesForProvider([
    { role: 'system', content: 'S' },
    { role: 'user', content: 'U' },
    { role: 'assistant', content: 'Je lance.', tool_calls: [{ id: 'c', type: 'function', function: { name: 'f', arguments: '{}' } }] },
    { role: 'tool', tool_call_id: 'c', content: 'r' },
  ]);
  assert.equal(changed, false);
});
