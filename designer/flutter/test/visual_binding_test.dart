import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:hug_studio_flutter/visual_binding.dart';
import 'package:hug_studio_flutter/visual_design.dart';

import 'visual_design_test.dart'
    show visualSource, file, create, result, exportKey;

const heading = {'id': 'heading_1', 'kind': 'heading', 'text': 'Repair night'};
VisualDesign sketch([List<Data> layers = const [heading]]) {
  final blank = VisualDesign({
    'editable': true,
    'version': 1,
    'blank': true,
    'scope': 'New application',
    'revision': 'blank',
    'layout': 'stack',
    'tools': <String, dynamic>{},
    'design': {'blocks': <Data>[], 'results': <String, dynamic>{}},
  });
  blank.edit(() => blank.design['blocks'] = jsonDecode(jsonEncode(layers)));
  return blank;
}

Data module() => jsonDecode(jsonEncode(visualSource()));

void main() {
  test(
    'pin only the selected tool in one undoable edit of the detached module',
    () {
      final source = module();
      source['preference'] = 'grid';
      source['order'] = [1];
      source['appearance'] = [
        {
          'scope': file,
          'rules': {
            'shared': {'scale': 110},
          },
        },
      ];
      source['organization']['groups'] = {create: 'Workshop'};
      source['design']['blocks'] = [
        {'id': 'note', 'kind': 'text', 'text': 'Saved'},
      ];
      source['design']['results'][result] = {
        'wide': {'kind': 'table'},
      };
      source['design']['forms'] = {
        create: {'confirmation': 'Record this entry?'},
      };
      final before = jsonEncode(source);
      final blank = sketch();
      final draft = jsonEncode(blank.draft);
      final bound = bindSketch(blank, source, result);
      expect(bound.blocks, [
        heading,
        {'id': 'tool_0_1', 'kind': 'tool', 'target': result},
        ...source['design']['blocks'],
      ]);
      expect(bound.design['members'], isNull);
      expect(bound.visible.map((b) => b['target']).whereType<String>(), [
        result,
        create,
        exportKey,
      ]);
      final proposal = bound.proposal();
      expect(proposal['scope'], file);
      expect(proposal['visual_revision'], 'reviewed');
      expect(proposal['layout'], 'grid');
      expect(proposal['order'], [1]);
      expect(proposal['organization'], source['organization']);
      expect(bound.design['forms'], source['design']['forms']);
      expect(bound.design['results'], source['design']['results']);
      expect(bound.layers, source['appearance']);
      expect(proposal.containsKey('appearance'), isFalse);
      expect(bound.dirty, isTrue);
      expect(bound.past, hasLength(1));
      bound.step(redo: false);
      expect(bound.dirty, isFalse);
      expect(bound.proposal(), VisualDesign(source).proposal());
      bound.step(redo: true);
      expect(bound.proposal(), proposal);
      bound.blocks.first['text'] = 'Local change';
      bound.blocks.last['text'] = 'Changed locally';
      bound.source['tools'][create]['name'] = 'different';
      expect(jsonEncode(source), before);
      expect(jsonEncode(blank.draft), draft);
    },
  );

  test(
    'existing nested placement and hidden sibling remain exactly where saved',
    () {
      final source = module();
      source['design']['members'] = [create, result];
      source['design']['blocks'] = [
        {'kind': 'tool', 'id': 'other', 'target': exportKey},
        {
          'kind': 'row',
          'id': 'row',
          'children': [
            {
              'kind': 'tool',
              'id': 'reader',
              'target': result,
              'label': 'Recorded tasks',
            },
            {'kind': 'tool', 'id': 'writer', 'target': create, 'flex': 2},
          ],
        },
      ];
      expect(bindingTargets(source), [create, result]);
      final bound = bindSketch(sketch(), source, create);
      expect(bound.blocks, [heading, ...source['design']['blocks']]);
      expect(bound.members, [create, result]);
      expect(bound.design['members'], [create, result]);
      expect(VisualDesign.flatten(bound.visible).map((b) => b['id']), [
        'heading_1',
        'row',
        'reader',
        'writer',
      ]);
      expect(
        () => bindSketch(sketch(), source, exportKey),
        throwsFormatException,
      );
    },
  );

  test('rename just incoming collisions and retarget forward links without changing text', () {
    final source = module();
    final original = [
      {
        'id': 'card_1',
        'kind': 'card',
        'children': [heading],
      },
      {'id': 'reuse_1', 'kind': 'reuse', 'target': 'card_1'},
    ];
    source['design']['blocks'] = original;
    final blank = sketch([
      {
        'id': 'reuse_1',
        'kind': 'reuse',
        'target': 'card_1',
        'label': 'My copy',
      },
      {
        'id': 'card_1',
        'kind': 'card',
        'style': {
          'shared': {'scale': 120},
        },
        'children': [
          {...heading, 'text': 'card_1'},
          {'id': 'heading_2', 'kind': 'heading', 'text': 'Keep this id'},
        ],
      },
      {'id': 'tool_0_1', 'kind': 'text', 'text': 'Keep tool ids reserved'},
    ]);
    final first = bindSketch(blank, source, create);
    expect(first.proposal(), bindSketch(blank, source, create).proposal());
    final copy = first.blocks.first, card = first.blocks[1];
    expect(copy['id'], 'reuse_2');
    expect(copy['target'], 'card_2');
    expect(card['id'], copy['target']);
    expect(card['style'], blank.blocks[1]['style']);
    expect(card['children'][0], {
      ...heading,
      'id': 'heading_3',
      'text': 'card_1',
    });
    expect(card['children'][1]['id'], 'heading_2');
    expect(first.blocks.skip(4), original);
    expect(first.complete.last['target'], exportKey);
    expect(
      first.complete.firstWhere((b) => b['target'] == result)['id'],
      'tool_0_1',
    );
    expect(blank.blocks.first['target'], 'card_1');
    expect(VisualGroups(first.blocks).check(), isNull);
  });

  test('only verified qualified names remain available after rescan', () {
    final source = module();
    source['organization']['hidden'] = [exportKey];
    expect(bindingTargets(source), [create, result]);
    for (final key in [
      'create_activity',
      'other.py:create_activity',
      exportKey,
      '$file:missing',
    ]) {
      expect(() => bindSketch(sketch(), source, key), throwsFormatException);
    }
    final nested =
        jsonDecode(jsonEncode(source).replaceAll(file, 'jobs/$file')) as Data;
    expect(bindingTargets(nested), ['jobs/$create', 'jobs/$result']);
    expect(bindSketch(sketch(), nested, 'jobs/$result').scope, 'jobs/$file');
    final bad = module();
    bad['tools'][result]['target'] = bad['tools'][create]['target'];
    for (final invalid in [
      bad,
      {...source, 'scope': '../$file'},
      {...source, 'revision': ''},
      {...source, 'version': 2},
      {...source, 'stale': true},
      {...source, 'editable': false},
      {
        ...source,
        'result_reset': {'width': 'wide', 'target': result},
      },
      {
        ...source,
        'unfinished': {'name': 'create_activity'},
      },
      {
        ...source,
        'targets': [create, result],
      },
      {...source, 'design': {}},
    ]) {
      expect(bindingTargets(invalid), isEmpty);
      expect(
        () => bindSketch(sketch(), invalid, create),
        throwsFormatException,
      );
    }
  });

  test('refuse incompatible drafts, broken links and excessive combined placements', () {
    final source = module();
    source['design']['blocks'] = [
      {
        'id': 'card_1',
        'kind': 'card',
        'children': [heading],
      },
    ];
    for (final blank in [
      sketch([]),
      sketch()..draft['layout'] = 'stack',
      sketch()..draft['appearance'] = {'project': {}},
      sketch()..curate(true),
      sketch([
        {'kind': 'tool', 'id': 't', 'target': result},
      ]),
      sketch([
        {'kind': 'reuse', 'id': 'ref', 'target': 'card_1'},
      ]),
      sketch([heading, heading]),
      sketch([
        {...heading, 'text': ' '},
      ]),
      sketch(
        List.generate(
          510,
          (i) => <String, dynamic>{'id': 'd_$i', 'kind': 'divider'},
        ),
      ),
      VisualDesign(source),
    ]) {
      final before = jsonEncode(blank.draft);
      expect(() => bindSketch(blank, source, create), throwsFormatException);
      expect(jsonEncode(blank.draft), before);
    }
  });
}
