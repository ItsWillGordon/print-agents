# The rules the code enforces

Every row is a rule that lives in code in this repo, with the file that holds it and a test that fails if it stops
holding. The test suite checks that each file and test named here exists.

## What the gate stops and what it doesn't

The gate makes a start need three things in a signed record: a file that passed the scan, a ready line for that exact file, and a message the owner typed that contains that line's code. It does not stop a process running as the same user, including an agent with a shell, from forging those records or running the capture hook itself. It is a seatbelt and an audit trail, not a sandbox. Isolation means running the gate under a different account.

The rows under "The records", "The answer and the start" and "The hooks" hold against mistakes, against lines
written without the key, and against instructions planted in a page or a file. They do not hold against a process
that reads the key or runs the capture hook, and the hook rows are text matching.

## Where the numbers come from

`tools/printgate limits` prints the limits in force. Each is marked:

- **maker**: the build volume, 250 x 250 x 250 mm for the Kobra S1. Check the maker's page; it was not verified
  while writing this repo.
- **example**: a placeholder chosen so the scan has something to enforce. Temperatures, flow, feed rate, retraction,
  heights and the material list are all examples. They are not tuned values for any printer or filament. Put your
  own in `printer.json` (see [setup.md](setup.md)).
- **yours**: a value from your `printer.json`.

## The file: the limit scan (`scan.py`, `limits.py`)

| Rule | Enforced in | Covered by |
|---|---|---|
| No nozzle target above the maximum, in the moves or the settings | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_nozzle_above_the_maximum`](../tools/tests/test_scan.py) |
| No bed target above the maximum | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_bed_above_the_maximum`](../tools/tests/test_scan.py) |
| No extrusion while the nozzle target is below the minimum | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_extruding_below_the_nozzle_minimum`](../tools/tests/test_scan.py) |
| Only materials on the list | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_material_must_be_on_the_list`](../tools/tests/test_scan.py) |
| Flow under the cap on every move that pushes plastic, short, Z-only and diagonal moves included | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_flow_is_worked_out_on_every_move_that_pushes_plastic`](../tools/tests/test_scan.py) |
| Filament pushed in one place is capped, added up across moves; an E-only push has its flow checked too | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_filament_pushed_without_moving`](../tools/tests/test_scan.py) |
| E values only after relative mode is set | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_e_values_need_relative_mode_first`](../tools/tests/test_scan.py) |
| Travel close to the plate is capped, added up across hops, before the first extrusion too | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_no_long_travel_close_to_the_plate`](../tools/tests/test_scan.py) |
| Feed rate under the cap | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_feed_rate_cap`](../tools/tests/test_scan.py) |
| Every move inside the build volume; the top height itself is allowed | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_moves_stay_inside_the_machine_and_the_top_is_inclusive`](../tools/tests/test_scan.py) |
| No move below the minimum height once printing began | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_no_move_into_the_plate`](../tools/tests/test_scan.py) |
| Retraction under the cap, added up across moves | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_retraction_is_added_up_across_moves`](../tools/tests/test_scan.py) |
| No machine-setting command | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_machine_setting_commands_are_refused`](../tools/tests/test_scan.py) |
| Only the commands and spellings on the allowlist | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_anything_not_on_the_allowlist_is_refused`](../tools/tests/test_scan.py) |
| No homing after printing began; no move after the motors are off | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_no_homing_after_printing_began_and_no_moves_after_motors_off`](../tools/tests/test_scan.py) |
| One settings block, no key set twice | [`scan.py`](../tools/pgate/scan.py) | [`ScanTests.test_the_settings_block_is_required_and_unambiguous`](../tools/tests/test_scan.py) |
| A limit that cannot be read is an error, never a looser default | [`limits.py`](../tools/pgate/limits.py) | [`LimitsConfigTests.test_a_limit_that_cannot_be_read_is_an_error_not_a_default`](../tools/tests/test_scan.py) |
| A config file or state folder open to others, or reached through a link, is refused | [`limits.py`](../tools/pgate/limits.py) | [`LimitsConfigTests.test_a_config_others_could_have_written_is_refused`](../tools/tests/test_scan.py) |

## The package (`package.py`)

| Rule | Enforced in | Covered by |
|---|---|---|
| A second package glued on in front or behind is refused | [`package.py`](../tools/pgate/package.py) | [`LayoutTests.test_a_second_package_glued_on_either_side`](../tools/tests/test_package.py) |
| No bytes before, after or between the entries | [`package.py`](../tools/pgate/package.py) | [`LayoutTests.test_bytes_before_after_or_between`](../tools/tests/test_package.py) |
| No archive comment, entry comment or extra field | [`package.py`](../tools/pgate/package.py) | [`LayoutTests.test_no_comments_and_no_extra_fields`](../tools/tests/test_package.py) |
| The local header and the directory must agree on method, sizes and checksum | [`package.py`](../tools/pgate/package.py) | [`LayoutTests.test_the_two_listings_of_an_entry_must_agree`](../tools/tests/test_package.py) |
| Only three exact entry names are accepted | [`package.py`](../tools/pgate/package.py) | [`LayoutTests.test_only_the_three_known_entry_names`](../tools/tests/test_package.py) |
| No archive inside an entry | [`package.py`](../tools/pgate/package.py) | [`LayoutTests.test_no_archive_inside_an_entry`](../tools/tests/test_package.py) |
| The checksum must match the G-code | [`package.py`](../tools/pgate/package.py) | [`LayoutTests.test_checksum_and_required_entries`](../tools/tests/test_package.py) |
| No entry unpacks past its cap | [`package.py`](../tools/pgate/package.py) | [`BoundTests.test_an_entry_that_inflates_far_past_its_cap`](../tools/tests/test_package.py) |
| A size field that lies low does not unbound the read | [`package.py`](../tools/pgate/package.py) | [`BoundTests.test_a_size_field_that_lies_low`](../tools/tests/test_package.py) |
| Line length and line count are capped | [`package.py`](../tools/pgate/package.py) | [`BoundTests.test_a_single_enormous_line`](../tools/tests/test_package.py) |
| Printable text and line feeds only | [`package.py`](../tools/pgate/package.py) | [`BoundTests.test_only_printable_text_and_line_feeds_in_the_plate`](../tools/tests/test_package.py) |
| A carriage return cannot hide a command | [`package.py`](../tools/pgate/package.py) | [`BoundTests.test_a_carriage_return_cannot_hide_a_command`](../tools/tests/test_package.py) |
| No DOCTYPE or entity is parsed | [`package.py`](../tools/pgate/package.py) | [`BoundTests.test_no_doctype_or_entities_are_parsed`](../tools/tests/test_package.py) |

## The records (`ledger.py`, `paths.py`)

| Rule | Enforced in | Covered by |
|---|---|---|
| A line written without the key does not verify | [`ledger.py`](../tools/pgate/ledger.py) | [`ChainTests.test_a_line_typed_by_hand`](../tools/tests/test_ledger.py) |
| A signed line that was changed does not verify | [`ledger.py`](../tools/pgate/ledger.py) | [`ChainTests.test_a_signed_line_changed`](../tools/tests/test_ledger.py) |
| A line removed from the middle or the end is noticed | [`ledger.py`](../tools/pgate/ledger.py) | [`ChainTests.test_a_line_removed_from_the_middle_or_the_end`](../tools/tests/test_ledger.py) |
| A line pasted in again is noticed | [`ledger.py`](../tools/pgate/ledger.py) | [`ChainTests.test_a_line_replayed`](../tools/tests/test_ledger.py) |
| A deleted record file refuses; it does not start an empty history | [`ledger.py`](../tools/pgate/ledger.py) | [`ChainTests.test_the_record_file_deleted`](../tools/tests/test_ledger.py) |
| Older records under the current head are noticed | [`ledger.py`](../tools/pgate/ledger.py) | [`ChainTests.test_an_old_copy_of_the_records_with_the_current_head`](../tools/tests/test_ledger.py) |
| The key and the state folder must be closed to other users | [`paths.py`](../tools/pgate/paths.py) | [`ChainTests.test_a_key_others_can_read_is_refused`](../tools/tests/test_ledger.py) |
| Record files that are links are not followed | [`paths.py`](../tools/pgate/paths.py) | [`ChainTests.test_record_files_that_are_links_are_not_followed`](../tools/tests/test_ledger.py) |

## The answer and the start (`gate.py`)

| Rule | Enforced in | Covered by |
|---|---|---|
| No answer on record, no start | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_no_answer_no_start`](../tools/tests/test_gate.py) |
| A yes without the ready line's code starts nothing | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_a_yes_without_the_code_starts_nothing`](../tools/tests/test_gate.py) |
| A code is consonant, digit, dash, digit, consonant: it cannot spell a word, and it is matched as a whole token | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_a_code_cannot_spell_a_word`](../tools/tests/test_gate.py) |
| One open ready line per file; a new one replaces the old; a second within 20 seconds is refused | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_one_open_ready_line_per_file_and_a_cool_down`](../tools/tests/test_gate.py) |
| The start command has no option that carries words | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_the_start_command_has_no_way_to_carry_words`](../tools/tests/test_gate.py) |
| An answer starts the ready line it names and no other | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_one_yes_starts_the_line_it_names_and_no_other`](../tools/tests/test_gate.py) |
| An answer to a replaced ready line starts nothing | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_two_ready_lines_for_one_file_need_two_answers`](../tools/tests/test_gate.py) |
| A later no with the code takes the yes back | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_a_later_no_with_the_code_takes_the_yes_back`](../tools/tests/test_gate.py) |
| A used ready line and a used answer stay used | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_a_used_line_and_a_used_yes_stay_used`](../tools/tests/test_gate.py) |
| A ready line lasts 10 minutes, an answer 5 | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_clocks`](../tools/tests/test_gate.py) |
| Nothing the owner types is kept unless it carries a waiting code | [`gate.py`](../tools/pgate/gate.py) | [`LaneTests.test_nothing_the_owner_types_is_kept_without_a_waiting_code`](../tools/tests/test_gate.py) |
| A file over a limit gets no record and no ready line | [`gate.py`](../tools/pgate/gate.py) | [`FileTests.test_a_file_that_breaks_a_limit_gets_no_record_and_no_ready_line`](../tools/tests/test_gate.py) |
| A file swapped after the answer is refused | [`gate.py`](../tools/pgate/gate.py) | [`FileTests.test_a_file_swapped_after_the_yes`](../tools/tests/test_gate.py) |
| A record made under other limits does not count | [`gate.py`](../tools/pgate/gate.py) | [`FileTests.test_limits_tightened_after_the_record`](../tools/tests/test_gate.py) |
| The printer is read again before the start | [`gate.py`](../tools/pgate/gate.py) | [`PrinterTests.test_the_printer_became_busy_after_the_yes`](../tools/tests/test_gate.py) |
| A refused start spends the answer and is not sent again | [`gate.py`](../tools/pgate/gate.py) | [`PrinterTests.test_a_refused_start_spends_the_yes_and_is_not_sent_again`](../tools/tests/test_gate.py) |
| One start at a time | [`gate.py`](../tools/pgate/gate.py) | [`PrinterTests.test_one_start_at_a_time`](../tools/tests/test_gate.py) |
| The printer interface has three calls and no others | [`sim.py`](../tools/pgate/sim.py) | [`PrinterTests.test_the_printer_interface_has_three_calls`](../tools/tests/test_gate.py) |
| Lines made without the key start nothing | [`gate.py`](../tools/pgate/gate.py) | [`ForgeryTests.test_hand_made_ready_and_yes_lines`](../tools/tests/test_gate.py) |
| Deleting or cutting the record file does not un-spend an answer | [`gate.py`](../tools/pgate/gate.py) | [`ForgeryTests.test_deleting_or_cutting_the_records_does_not_unspend_a_yes`](../tools/tests/test_gate.py) |

## The hooks (`hooks/`)

| Rule | Enforced in | Covered by |
|---|---|---|
| The guard blocks when it cannot parse its input | [`guard.py`](../hooks/guard.py) | [`GuardFailsClosedTests.test_input_it_cannot_parse_blocks`](../tools/tests/test_hooks.py) |
| The guard blocks when it cannot start | [`guard.py`](../hooks/guard.py) | [`GuardFailsClosedTests.test_an_error_of_its_own_blocks`](../tools/tests/test_hooks.py) |
| Calls whose text names the gate's state or the capture hook are denied, for every caller | [`guard.py`](../hooks/guard.py) | [`GuardStateTests.test_calls_that_name_the_state_are_denied`](../tools/tests/test_hooks.py) |
| Commands whose text loads the gate module directly are denied, for every caller | [`guard.py`](../hooks/guard.py) | [`GuardStateTests.test_loading_the_gate_module_directly_is_denied`](../tools/tests/test_hooks.py) |
| A subagent's command may use the tool only as plain check or limits | [`guard.py`](../hooks/guard.py) | [`GuardSubagentTests.test_gate_commands_are_for_the_main_session`](../tools/tests/test_hooks.py) |
| The capture hook never blocks a prompt | [`capture.py`](../hooks/capture.py) | [`CaptureTests.test_it_never_blocks_a_prompt`](../tools/tests/test_hooks.py) |

## What is not enforced

- That the owner saw the ready line or understood it. The answer proves they typed the code, nothing more.
- A process running as the same user can read the key and sign any record, or run the capture hook with a message
  of its own.
- Saving the whole state folder and putting it back replays what was in it, a used answer included. One test pins
  this so the docs stay honest:
  [`ForgeryTests.test_what_is_not_stopped_restoring_the_whole_folder_replays_it`](../tools/tests/test_gate.py).
- The guard matches text. A name built at run time, a script written to disk first, or a renamed copy passes it.
- Whether the bed is clear, and whether the part is any good.
- Acceleration, jerk and pressure advance are not modelled; commands that set them are refused.
- Anything a real printer's firmware would bound. There is no real printer here.
