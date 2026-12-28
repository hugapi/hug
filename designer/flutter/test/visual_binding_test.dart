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
  const signature = {
    'name': 'sketched',
    'path': 'proposal.py',
    'result': 'str',
    'fields': [
      {
        'name': 'title',
        'kind': 'str',
        'nullable': false,
        'initial': {'kind': 'required'},
      },
      {
        'name': 'number',
        'kind': 'int',
        'nullable': false,
        'initial': {'kind': 'value', 'value': '74'},
      },
      {
        'name': 'flag',
        'kind': 'bool',
        'nullable': false,
        'initial': {'kind': 'required'},
      },
      {
        'name': 'mode',
        'kind': 'str',
        'nullable': false,
        'choices': ['Fast', 'Slow'],
        'initial': {'kind': 'value', 'value': 'Fast'},
      },
    ],
  };
  const draft = {
    'kind': 'draft',
    'signature': signature,
    'id': 'draft_1',
    'label': 'My form',
    'style': {
      'shared': {'scale': 110},
    },
    'variants': {
      'wide': {'padding': 16},
    },
  };
  Data typed() {
    final source = module();
    final tool = source['tools'][exportKey];
    tool['result_type'] = 'str';
    tool['fields'].insertAll(0, [
      {
        'name': 'mode',
        'control': 'select',
        'type': 'Literal["Fast", "Slow"]',
        'required': false,
        'choices': ['Fast', 'Slow'],
      },
      {
        'name': 'flag',
        'control': 'select',
        'type': 'bool',
        'required': true,
        'choices': [],
      },
      {
        'name': 'number',
        'control': 'number',
        'type': 'int',
        'required': false,
        'choices': [],
      },
    ]);
    return jsonDecode(jsonEncode(source));
  }

  const titleOnly = {
    'name': 'record',
    'path': 'proposal.py',
    'fields': [
      {
        'name': 'title',
        'kind': 'str',
        'nullable': false,
        'initial': {'kind': 'required'},
      },
    ],
  };

  test('Edit one sketch by ID and keep traversal order through undo', () {
    final blank = sketch();
    final first = blank.sketchForm(signature, after: 'heading_1');
    final second = blank.sketchForm(signature, after: first, add: true);
    expect(second, isNot(first));
    expect(blank.sketchForm(titleOnly, id: second), second);
    expect(blank.unboundForms.map((layer) => layer['signature']), [
      signature,
      titleOnly,
    ]);
    expect(blank.unbound?['id'], first);
    blank.step(redo: false);
    expect(blank.unboundForms.last['signature'], signature);
    blank.step(redo: false);
    expect(
      () => blank.sketchForm(titleOnly, id: second),
      throwsFormatException,
    );
    expect(
      () => blank.sketchForm(titleOnly, id: 'heading_1'),
      throwsFormatException,
    );
    blank.step(redo: true);
    blank.step(redo: true);
    expect(blank.unboundForms.last['signature'], titleOnly);
    expect(blank.sketchForm(titleOnly), first);
  });

  const nested = {
    'kind': 'card',
    'id': 'group',
    'children': [
      {'kind': 'draft', 'id': 'second', 'signature': titleOnly, 'padding': 8},
    ],
  };

  test('Bind each nested form by ID in one reversible module edit', () {
    final blank = sketch([heading, draft, nested]);
    final source = typed();
    final before = jsonEncode([blank.draft, source]);
    const choices = {'second': create};
    final bound = bindSketch(blank, source, exportKey, additional: choices);
    expect(bound.unboundForms, isEmpty);
    expect(bound.blocks[1]['target'], exportKey);
    expect(bound.blocks[1]['label'], 'My form');
    expect(bound.blocks.last['children'], [
      {'kind': 'tool', 'id': 'second', 'target': create, 'padding': 8},
    ]);
    expect(bound.complete.last['target'], result);
    expect(jsonEncode(bound.proposal()), isNot(contains('signature')));
    expect(jsonEncode([blank.draft, source]), before);
    final proposal = bound.proposal();
    bound.step(redo: false);
    expect(bound.dirty, isFalse);
    bound.step(redo: true);
    expect(bound.proposal(), proposal);
  });

  test(
    'Require one eligible choice per remaining layer, without partial edits',
    () {
      final blank = sketch([draft, nested]);
      final source = typed();
      final before = jsonEncode([blank.draft, source]);
      for (final choices in <Map<String, String>>[
        {},
        {'second': exportKey},
        {'second': result},
        {'second': 'other.py:create_activity'},
        {'second': create, 'draft_1': exportKey},
        {'second': create, 'stale': create},
      ]) {
        expect(
          () => bindSketch(blank, source, exportKey, additional: choices),
          throwsFormatException,
        );
      }
      expect(jsonEncode([blank.draft, source]), before);
      for (final changed in [
        typed()..['organization']['hidden'] = [create],
        typed()..['design']['members'] = [exportKey],
        typed()..['tools'][create]['fields'][0]['name'] = 'renamed',
        typed()
          ..['design']['blocks'] = [
            {'kind': 'tool', 'id': 'pinned', 'target': create},
          ],
        typed()
          ..['design']['blocks'] = [
            {...heading, 'id': 'second'},
          ],
      ]) {
        expect(
          () => bindSketch(
            blank,
            changed,
            exportKey,
            additional: const {'second': create},
          ),
          throwsFormatException,
        );
      }
      for (final layers in <List<Data>>[
        [
          draft,
          {...nested, 'kind': 'stack'},
        ],
        [
          draft,
          nested,
          {'kind': 'reuse', 'id': 'copy', 'target': 'group'},
        ],
        [draft],
        [heading],
      ]) {
        expect(
          () => bindSketch(
            sketch(layers),
            source,
            exportKey,
            additional: const {'second': create},
          ),
          throwsFormatException,
        );
      }
    },
  );

  test('Bind and undo the chosen layout and placement together', () {
    final blank = sketch()..draft['layout'] = 'grid';
    final source = module()..['preference'] = 'stack';
    final bound = bindSketch(blank, source, exportKey);
    expect(bound.draft['layout'], 'grid');
    bound.step(redo: false);
    expect(bound.draft['layout'], 'stack');
    expect(bound.dirty, isFalse);
    bound.step(redo: true);
    expect(bound.draft['layout'], 'grid');
  });

  test('Keep a completed form outside decorative and shared layers', () {
    for (final kind in ['stack', 'column']) {
      final blank = sketch([
        {
          'kind': kind,
          'id': 'holder',
          'children': [heading],
        },
        if (kind == 'column')
          {'kind': 'reuse', 'id': 'copy', 'target': 'holder'},
      ]);
      blank.sketchForm(signature, after: 'heading_1');
      expect(blank.blocks[1]['signature'], signature);
      expect(blank.blocks.first['children'], [heading]);
      expect(blank.rejection, isNull);
    }
  });

  test(
    'Only saved explicit public forms transfer, with no automatic siblings',
    () {
      final blank = sketch();
      blank.sketchForm(signature, after: 'heading_1');
      final bound = bindSketch(blank, typed(), exportKey);
      expect(bound.formPage, throwsFormatException);
      bound.saved = jsonEncode(bound.draft);
      final root = bound.formPage();
      expect(root['children'], [
        {'kind': 'heading', 'text': 'Repair night', 'level': 1},
        {
          'kind': 'form',
          'target': {'path': file, 'name': 'export_activity'},
          'binding': 'export_activity_form',
          'clear_on_success': [],
          'focus_on_success': null,
          'button': null,
        },
      ]);
      bound.tools[exportKey]['button_saved'] = true;
      bound.tools[exportKey]['button'] = 'Save receipt';
      expect(bound.formPage()['children'].last['button'], 'Save receipt');
      bound.tools[exportKey]['button'] = ' ';
      expect(bound.formPage, throwsFormatException);
      bound.tools[exportKey].remove('button_saved');
      bound.blocks.last['variants'] = {
        'narrow': {'visible': false},
      };
      bound.saved = jsonEncode(bound.draft);
      expect(bound.formPage, throwsFormatException);
      bound.blocks.last.remove('variants');
      bound.draft['organization']['hidden'] = [exportKey];
      bound.saved = jsonEncode(bound.draft);
      expect(bound.formPage, throwsFormatException);
    },
  );

  test('Bind the form inserted from the blank canvas without storing the signature', () {
    final blank = sketch();
    final id = blank.sketchForm(signature, after: 'heading_1');
    final bound = bindSketch(blank, typed(), exportKey);
    expect(bound.blocks, [
      heading,
      {'kind': 'tool', 'id': id, 'target': exportKey},
    ]);
    expect(bound.unbound, isNull);
    expect(blank.unbound?['signature'], signature);
  });

  test(
    'Bind one nested form in situ by typed names without exposing defaults',
    () {
      final source = typed();
      source['design']['blocks'] = [
        {'id': 'record', 'kind': 'tool', 'target': create, 'label': 'Original'},
      ];
      source['design']['forms'] = {
        exportKey: {'confirmation': 'Proceed?'},
      };
      source['order'] = [1];
      final before = jsonEncode(source);
      final blank = sketch([
        {
          'id': 'one',
          'kind': 'row',
          'children': [
            heading,
            draft,
            {'kind': 'divider', 'id': 'two'},
          ],
        },
      ]);
      final original = jsonEncode(blank.draft);
      final bound = bindSketch(blank, source, exportKey);
      final placement = {...draft}..remove('signature');
      expect(bound.blocks.first['children'], [
        heading,
        {...placement, 'kind': 'tool', 'target': exportKey},
        {'kind': 'divider', 'id': 'two'},
      ]);
      expect(bound.blocks.last, source['design']['blocks'].first);
      expect(
        VisualDesign.flatten(bound.complete)
            .where((b) => b['target'] == exportKey),
        hasLength(1),
      );
      expect(bound.design['forms'], source['design']['forms']);
      expect(bound.proposal()['order'], source['order']);
      expect(
        bound.tools[exportKey]['fields'],
        source['tools'][exportKey]['fields'],
      );
      for (final value in [
        'signature',
        'sketched',
        'proposal.py',
        '74',
        'Fast',
      ]) {
        expect(jsonEncode(bound.proposal()), isNot(contains(value)));
      }
      final saved = bound.proposal();
      bound.step(redo: false);
      expect(bound.proposal(), VisualDesign(source).proposal());
      bound.step(redo: true);
      expect(bound.proposal(), saved);
      expect(jsonEncode(blank.draft), original);
      expect(jsonEncode(source), before);
    },
  );

  test(
    'Unspecified return annotation permits scalar result with matching inputs',
    () {
      final unspecific = {...signature}..remove('result');
      final source = typed();
      source['tools'][exportKey]['result_type'] = 'float';
      final bound = bindSketch(
        sketch([
          {...draft, 'signature': unspecific},
        ]),
        source,
        exportKey,
      );
      expect(bound.blocks.single['target'], exportKey);
    },
  );

  test(
    'Wrong or inferred inputs and mismatched returns cannot bind a form',
    () {
      final blank = sketch([draft]);
      final original = jsonEncode(blank.draft);
      for (final change in <void Function(Data)>[
        (tool) => tool['result_type'] = null,
        (tool) => tool['result_type'] = 'bool',
        (tool) => tool['fields'].removeLast(),
        (tool) => tool['fields'][0]['name'] = 'other',
        (tool) => tool['fields'][0]['name'] = 'title',
        (tool) => tool['fields'][0]['choices'] = ['Slow', 'Fast'],
        (tool) => tool['fields'][0]['choices'] = 'Fast',
        (tool) => tool['fields'][0]['type'] = 'ModeEnum',
        (tool) => tool['fields'][1]['required'] = false,
        (tool) => tool['fields'][2]['type'] = 'float',
        (tool) => tool['fields'][2]['inferred_from_default'] = true,
        (tool) => tool['fields'][2]['required'] = true,
        (tool) => tool['fields'][2]['reference'] = true,
        (tool) => tool['fields'][3]['nullable'] = true,
        (tool) => tool['fields'][3]['name'] = '_secret',
        (tool) => tool['fields'][3]['type'] = null,
        (tool) => tool['fields'][3]['control'] = 'file',
        (tool) => tool['fields'][3] = null,
        (tool) => tool['fields'].add({'name': 'extra'}),
      ]) {
        final source = typed();
        change(source['tools'][exportKey]);
        final before = jsonEncode(source);
        expect(
          () => bindSketch(blank, source, exportKey),
          throwsFormatException,
        );
        expect(jsonEncode(source), before);
        expect(jsonEncode(blank.draft), original);
      }
    },
  );

  test('Refuse ambiguous, linked, layered and already placed forms', () {
    const group = {
      'id': 'container',
      'kind': 'card',
      'children': [draft],
    };
    for (final layers in <List<Data>>[
      [
        draft,
        {...draft, 'id': 'second'},
      ],
      [
        {...draft, 'signature': null},
      ],
      [
        {
          ...draft,
          'signature': {
            ...signature,
            'fields': [false],
          },
        },
      ],
      [
        {...draft, 'target': exportKey},
      ],
      [
        group,
        {'kind': 'reuse', 'id': 'copy', 'target': 'container'},
      ],
      [
        {
          'kind': 'stack',
          'id': 'stack',
          'children': [group],
        },
      ],
    ]) {
      expect(
        () => bindSketch(sketch(layers), typed(), exportKey),
        throwsFormatException,
      );
    }
    for (final block in [
      {
        'kind': 'column',
        'id': 'row',
        'children': [
          {'id': 'existing', 'kind': 'tool', 'target': exportKey},
        ],
      },
      {...heading, 'id': 'draft_1'},
    ]) {
      final source = typed();
      source['design']['blocks'] = [block];
      expect(
        () => bindSketch(sketch([draft]), source, exportKey),
        throwsFormatException,
      );
    }
  });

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

  test('Multi-form choices exclude readers and authored placements', () {
    final source = module();
    expect(bindingTargets(source, formsOnly: true), [create, exportKey]);
    source['design']['blocks'] = [
      {'id': 'placed', 'kind': 'tool', 'target': create},
    ];
    expect(bindingTargets(source, formsOnly: true), [exportKey]);
    source['organization']['hidden'] = [exportKey];
    expect(bindingTargets(source, formsOnly: true), isEmpty);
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
      sketch()..draft['layout'] = 'unsupported',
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
