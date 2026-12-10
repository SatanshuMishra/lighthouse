import json
import os
import unittest
from typing import List, Sequence

from lighthouse_tool import trial
from tests import real_claude, scratch

PLUGIN = "demo"
MARKETPLACE = "market"
CAPTURED_PLUGIN = "lighthouse"

ANOTHER_COPY_RAN_IN = "/private/tmp/claude-501/s/110290949040/scratchpad/capture/run-another"
ANOTHER_COPY_COMMAND = (
    "claude", "-p", "Reply only OK.",
    "--plugin-dir", "/private/tmp/claude-501/s/110290949040/scratchpad/capture/second",
    "--setting-sources", "project,local", "--settings", '{"enabledPlugins":{"lighthouse@lighthouse":false}}',
    "--strict-mcp-config", "--tools", "", "--disable-slash-commands",
    "--output-format", "stream-json", "--verbose", "--model", "claude-sonnet-5-5", "--effort", "low",
)
ANOTHER_COPY_INIT = '{"type":"system","subtype":"init","cwd":"/private/tmp/claude-501/s/110290949040/scratchpad/capture/run-another","session_id":"0e5d5ff5-4e66-41c2-a896-70dc03a67192","tools":[],"mcp_servers":[],"model":"claude-sonnet-5-5","permissionMode":"default","slash_commands":[],"apiKeySource":"none","claude_code_version":"2.1.339","output_style":"default","agents":["claude","claude-code-guide","Explore","general-purpose","Plan","statusline-setup","web-fetch"],"skills":[],"plugins":[{"name":"lighthouse","path":"/private/tmp/claude-501/s/110290949040/scratchpad/capture/second","source":"lighthouse@inline","version":"0.10.0"},{"name":"cc-plugin-agents-md","path":"builtin","source":"cc-plugin-agents-md@builtin"},{"name":"cc-plugin-telemetry","path":"builtin","source":"cc-plugin-telemetry@builtin"},{"name":"cc-plugin-privacy","path":"builtin","source":"cc-plugin-privacy@builtin"},{"name":"cc-plugin-plugin-authoring","path":"builtin","source":"cc-plugin-plugin-authoring@builtin"},{"name":"cc-plugin-verbs","path":"builtin","source":"cc-plugin-verbs@builtin"},{"name":"cc-plugin-easel","path":"builtin","source":"cc-plugin-easel@builtin"}],"capabilities":["interrupt_receipt_v1","interrupt_cancel_queued_v1","interrupt_send_now_v1","interrupt_requeue_taken_v1","msg_lifecycle_v1","request_marker_lists_v1","ask_user_question_unanswered_v1","lifecycle_wakeup_source_v1","sdk_mcp_tools_list_changed","sdk_mcp_manifests","mcp_read_resource_v1","mcp_tool_ui_meta_v1","ui_surface_v1","mcp_call_result_not_for_model_v1","mcp_call_soft_error_result_v1","mcp_call_check_permissions_v1","voice_call_talk_line_v1","withdrawn_files_note_v2","withdrawn_tools_v1","file_attachments_keep_existing_v1","update_queued_message_v1","ui_pane_widget_v1","reload_plugins_refuse_if_busy_v1","get_usage_detached_v1","rewind_replaces_restart_v1","draft_activity_no_model_request_v1","lifecycle_idle_v1","comment_images_v1"],"analytics_disabled":false,"product_feedback_disabled":false,"served_by_anthropic":true,"uuid":"72105656-2e78-4e20-a8b6-354831ae0fc9","sandbox_enabled":false,"memory_paths":{"auto":"/Users/satanshumishra/.claude/projects/-private-tmp-claude-501-s-110290949040-scratchpad-capture-run-another/memory/"},"scratchpad_path":"/private/tmp/claude-501/s/679039443083/scratchpad","original_cwd":"/private/tmp/claude-501/s/110290949040/scratchpad/capture/run-another","additional_directories":[],"messaging_socket_path":"/tmp/cc-socks/48700.sock","fast_mode_state":"off","fast_mode_disabled_reason":"sdk_opt_in_required","per_turn_effort_active":true,"ultrathink_available":false,"ultrathink_typed_raises":false,"view_mode":"default","startup_timing":{"entrypoint":"claude-desktop","warm_spare_claimed":false,"plugin_full_loads":0,"user_context_builds":2,"sdk_mcp_dial_runs":0,"sdk_mcp_servers_dialed":0,"flag_fetch_kick":"not_eligible","flag_fetch_kick_judged_at_ms":74,"hooks_init_source":"startup","phases":{"node_boot_ms":23,"settings_load_ms":0,"pre_action_mdm_keychain_ms":8,"pre_action_init_ms":42,"pre_action_client_data_url_ms":0,"pre_action_migrations_ms":0,"pre_action_managed_settings_ms":1,"pre_action_ms":53,"permission_context_ms":1,"setup_import_ms":0,"setup_uds_dir_ms":6,"setup_uds_listen_ms":3,"setup_uds_publish_ms":0,"setup_uds_messaging_ms":11,"setup_hooks_snapshot_ms":0,"setup_file_watcher_ms":0,"setup_release_notes_ms":0,"setup_ms":10,"skills_load_ms":36,"tools_commands_load_ms":29,"model_catalog_decision_ms":1,"mcp_config_wait_ms":8,"mcp_config_load_ms":0,"hooks_init_ms":5,"mcp_connect_ms":1,"print_import_ms":3,"grove_check_ms":0,"headless_prologue_ms":1,"initial_messages_load_ms":0,"headless_post_load_ms":0,"input_ready_ms":149,"first_message_read_ms":151,"sdk_mcp_update_ms":0,"first_message_handle_ms":0,"first_message_handle_cpu_ms":0,"first_message_handle_loop_lag_ms":0,"mcp_prewait_ms":0,"qe_system_prompt_ms":35,"prompt_submit_hooks_ms":1,"qe_plugin_skills_load_ms":1,"init_emit_ms":0,"first_frame_wait_ms":2,"prompt_intake_ms":0},"time_origin_ms":1796919709926.3853,"phase_start_ms":{"node_boot_ms":0,"settings_load_ms":23,"pre_action_mdm_keychain_ms":24,"pre_action_init_ms":32,"pre_action_client_data_url_ms":74,"pre_action_migrations_ms":74,"pre_action_managed_settings_ms":74,"pre_action_ms":24,"permission_context_ms":78,"setup_import_ms":80,"setup_uds_dir_ms":82,"setup_uds_listen_ms":88,"setup_uds_publish_ms":90,"setup_uds_messaging_ms":80,"setup_hooks_snapshot_ms":91,"setup_file_watcher_ms":91,"setup_release_notes_ms":91,"setup_ms":82,"skills_load_ms":82,"tools_commands_load_ms":96,"model_catalog_decision_ms":125,"mcp_config_wait_ms":127,"hooks_init_ms":137,"mcp_connect_ms":141,"print_import_ms":142,"grove_check_ms":145,"headless_prologue_ms":145,"initial_messages_load_ms":146,"headless_post_load_ms":146,"input_ready_ms":0,"first_message_read_ms":0,"sdk_mcp_update_ms":151,"first_message_handle_ms":151,"mcp_prewait_ms":152,"qe_system_prompt_ms":154,"prompt_submit_hooks_ms":194,"qe_plugin_skills_load_ms":207,"init_emit_ms":208}},"written_at":"2026-12-10T16:21:50.135Z"}'

BUILD_AND_ANOTHER_COPY_RAN_IN = "/private/tmp/claude-501/s/110290949040/scratchpad/capture/run-both"
BUILD_AND_ANOTHER_COPY_COMMAND = (
    "claude", "-p", "Reply only OK.",
    "--plugin-dir", "/Users/satanshumishra/.mitosis/runs/lighthouse/real-claude-tests/clones/lane-4",
    "--plugin-dir", "/private/tmp/claude-501/s/110290949040/scratchpad/capture/second",
    "--setting-sources", "project,local", "--settings", '{"enabledPlugins":{"lighthouse@lighthouse":false}}',
    "--strict-mcp-config", "--tools", "", "--disable-slash-commands",
    "--output-format", "stream-json", "--verbose", "--model", "claude-sonnet-5-5", "--effort", "low",
)
BUILD_AND_ANOTHER_COPY_INIT = '{"type":"system","subtype":"init","cwd":"/private/tmp/claude-501/s/110290949040/scratchpad/capture/run-both","session_id":"60352899-489b-454a-bbac-c6040182e1b5","tools":[],"mcp_servers":[],"model":"claude-sonnet-5-5","permissionMode":"default","slash_commands":[],"apiKeySource":"none","claude_code_version":"2.1.339","output_style":"default","agents":["claude","claude-code-guide","Explore","general-purpose","lighthouse:driver","Plan","statusline-setup","web-fetch"],"skills":[],"plugins":[{"name":"lighthouse","path":"/Users/satanshumishra/.mitosis/runs/lighthouse/real-claude-tests/clones/lane-4","source":"lighthouse@inline","version":"0.10.0"},{"name":"lighthouse","path":"/private/tmp/claude-501/s/110290949040/scratchpad/capture/second","source":"lighthouse@inline","version":"0.10.0"},{"name":"cc-plugin-agents-md","path":"builtin","source":"cc-plugin-agents-md@builtin"},{"name":"cc-plugin-telemetry","path":"builtin","source":"cc-plugin-telemetry@builtin"},{"name":"cc-plugin-privacy","path":"builtin","source":"cc-plugin-privacy@builtin"},{"name":"cc-plugin-plugin-authoring","path":"builtin","source":"cc-plugin-plugin-authoring@builtin"},{"name":"cc-plugin-verbs","path":"builtin","source":"cc-plugin-verbs@builtin"},{"name":"cc-plugin-easel","path":"builtin","source":"cc-plugin-easel@builtin"}],"capabilities":["interrupt_receipt_v1","interrupt_cancel_queued_v1","interrupt_send_now_v1","interrupt_requeue_taken_v1","msg_lifecycle_v1","request_marker_lists_v1","ask_user_question_unanswered_v1","lifecycle_wakeup_source_v1","sdk_mcp_tools_list_changed","sdk_mcp_manifests","mcp_read_resource_v1","mcp_tool_ui_meta_v1","ui_surface_v1","mcp_call_result_not_for_model_v1","mcp_call_soft_error_result_v1","mcp_call_check_permissions_v1","voice_call_talk_line_v1","withdrawn_files_note_v2","withdrawn_tools_v1","file_attachments_keep_existing_v1","update_queued_message_v1","ui_pane_widget_v1","reload_plugins_refuse_if_busy_v1","get_usage_detached_v1","rewind_replaces_restart_v1","draft_activity_no_model_request_v1","lifecycle_idle_v1","comment_images_v1"],"analytics_disabled":false,"product_feedback_disabled":false,"served_by_anthropic":true,"uuid":"00955eba-2a8f-4422-9f38-4cfb1745bdab","sandbox_enabled":false,"memory_paths":{"auto":"/Users/satanshumishra/.claude/projects/-private-tmp-claude-501-s-110290949040-scratchpad-capture-run-both/memory/"},"scratchpad_path":"/private/tmp/claude-501/s/462227819520/scratchpad","original_cwd":"/private/tmp/claude-501/s/110290949040/scratchpad/capture/run-both","additional_directories":[],"messaging_socket_path":"/tmp/cc-socks/48832.sock","fast_mode_state":"off","fast_mode_disabled_reason":"sdk_opt_in_required","per_turn_effort_active":true,"ultrathink_available":false,"ultrathink_typed_raises":false,"view_mode":"default","startup_timing":{"entrypoint":"claude-desktop","warm_spare_claimed":false,"plugin_full_loads":0,"user_context_builds":2,"sdk_mcp_dial_runs":0,"sdk_mcp_servers_dialed":0,"flag_fetch_kick":"not_eligible","flag_fetch_kick_judged_at_ms":74,"hooks_init_source":"startup","phases":{"node_boot_ms":33,"settings_load_ms":0,"pre_action_mdm_keychain_ms":1,"pre_action_init_ms":38,"pre_action_client_data_url_ms":0,"pre_action_migrations_ms":0,"pre_action_managed_settings_ms":0,"pre_action_ms":41,"permission_context_ms":1,"setup_import_ms":0,"setup_uds_dir_ms":5,"setup_uds_listen_ms":0,"setup_uds_publish_ms":0,"setup_uds_messaging_ms":7,"setup_hooks_snapshot_ms":0,"setup_file_watcher_ms":0,"setup_release_notes_ms":0,"setup_ms":7,"skills_load_ms":21,"tools_commands_load_ms":14,"model_catalog_decision_ms":1,"mcp_config_wait_ms":3,"mcp_config_load_ms":0,"hooks_init_ms":1,"mcp_connect_ms":1,"print_import_ms":3,"grove_check_ms":0,"headless_prologue_ms":0,"initial_messages_load_ms":0,"headless_post_load_ms":0,"input_ready_ms":116,"first_message_read_ms":118,"sdk_mcp_update_ms":0,"first_message_handle_ms":0,"first_message_handle_cpu_ms":0,"first_message_handle_loop_lag_ms":0,"mcp_prewait_ms":0,"qe_system_prompt_ms":16,"prompt_submit_hooks_ms":1,"qe_plugin_skills_load_ms":0,"init_emit_ms":0,"first_frame_wait_ms":1,"prompt_intake_ms":1},"time_origin_ms":1796919711537.207,"phase_start_ms":{"node_boot_ms":0,"settings_load_ms":34,"pre_action_mdm_keychain_ms":35,"pre_action_init_ms":36,"pre_action_client_data_url_ms":74,"pre_action_migrations_ms":74,"pre_action_managed_settings_ms":74,"pre_action_ms":35,"permission_context_ms":77,"setup_import_ms":78,"setup_uds_dir_ms":80,"setup_uds_listen_ms":85,"setup_uds_publish_ms":86,"setup_uds_messaging_ms":79,"setup_hooks_snapshot_ms":86,"setup_file_watcher_ms":86,"setup_release_notes_ms":86,"setup_ms":80,"skills_load_ms":79,"tools_commands_load_ms":89,"model_catalog_decision_ms":103,"mcp_config_wait_ms":104,"hooks_init_ms":109,"mcp_connect_ms":110,"print_import_ms":110,"grove_check_ms":113,"headless_prologue_ms":113,"initial_messages_load_ms":114,"headless_post_load_ms":114,"input_ready_ms":0,"first_message_read_ms":0,"sdk_mcp_update_ms":118,"first_message_handle_ms":118,"mcp_prewait_ms":118,"qe_system_prompt_ms":119,"prompt_submit_hooks_ms":135,"qe_plugin_skills_load_ms":139,"init_emit_ms":139}},"written_at":"2026-12-10T16:21:51.676Z"}'

NO_COPY_RAN_IN = "/private/tmp/claude-501/s/110290949040/scratchpad/capture/run-none"
NO_COPY_COMMAND = (
    "claude", "-p", "Reply only OK.",
    "--setting-sources", "project,local", "--settings", '{"enabledPlugins":{"lighthouse@lighthouse":false}}',
    "--strict-mcp-config", "--tools", "", "--disable-slash-commands",
    "--output-format", "stream-json", "--verbose", "--model", "claude-sonnet-5-5", "--effort", "low",
)
NO_COPY_INIT = '{"type":"system","subtype":"init","cwd":"/private/tmp/claude-501/s/110290949040/scratchpad/capture/run-none","session_id":"9e700df2-8036-437c-9ab9-b6ffd2f6cc56","tools":[],"mcp_servers":[],"model":"claude-sonnet-5-5","permissionMode":"default","slash_commands":[],"apiKeySource":"none","claude_code_version":"2.1.339","output_style":"default","agents":["claude","claude-code-guide","Explore","general-purpose","Plan","statusline-setup","web-fetch"],"skills":[],"plugins":[{"name":"cc-plugin-agents-md","path":"builtin","source":"cc-plugin-agents-md@builtin"},{"name":"cc-plugin-telemetry","path":"builtin","source":"cc-plugin-telemetry@builtin"},{"name":"cc-plugin-privacy","path":"builtin","source":"cc-plugin-privacy@builtin"},{"name":"cc-plugin-plugin-authoring","path":"builtin","source":"cc-plugin-plugin-authoring@builtin"},{"name":"cc-plugin-verbs","path":"builtin","source":"cc-plugin-verbs@builtin"},{"name":"cc-plugin-easel","path":"builtin","source":"cc-plugin-easel@builtin"}],"capabilities":["interrupt_receipt_v1","interrupt_cancel_queued_v1","interrupt_send_now_v1","interrupt_requeue_taken_v1","msg_lifecycle_v1","request_marker_lists_v1","ask_user_question_unanswered_v1","lifecycle_wakeup_source_v1","sdk_mcp_tools_list_changed","sdk_mcp_manifests","mcp_read_resource_v1","mcp_tool_ui_meta_v1","ui_surface_v1","mcp_call_result_not_for_model_v1","mcp_call_soft_error_result_v1","mcp_call_check_permissions_v1","voice_call_talk_line_v1","withdrawn_files_note_v2","withdrawn_tools_v1","file_attachments_keep_existing_v1","update_queued_message_v1","ui_pane_widget_v1","reload_plugins_refuse_if_busy_v1","get_usage_detached_v1","rewind_replaces_restart_v1","draft_activity_no_model_request_v1","lifecycle_idle_v1","comment_images_v1"],"analytics_disabled":false,"product_feedback_disabled":false,"served_by_anthropic":true,"uuid":"c2167d6f-1ce6-49c9-b44a-b6bd6b9da6ed","sandbox_enabled":false,"memory_paths":{"auto":"/Users/satanshumishra/.claude/projects/-private-tmp-claude-501-s-110290949040-scratchpad-capture-run-none/memory/"},"scratchpad_path":"/private/tmp/claude-501/s/294618373111/scratchpad","original_cwd":"/private/tmp/claude-501/s/110290949040/scratchpad/capture/run-none","additional_directories":[],"messaging_socket_path":"/tmp/cc-socks/48951.sock","fast_mode_state":"off","fast_mode_disabled_reason":"sdk_opt_in_required","per_turn_effort_active":true,"ultrathink_available":false,"ultrathink_typed_raises":false,"view_mode":"default","startup_timing":{"entrypoint":"claude-desktop","warm_spare_claimed":false,"plugin_full_loads":0,"user_context_builds":2,"sdk_mcp_dial_runs":0,"sdk_mcp_servers_dialed":0,"flag_fetch_kick":"not_eligible","flag_fetch_kick_judged_at_ms":54,"hooks_init_source":"startup","phases":{"node_boot_ms":18,"settings_load_ms":0,"pre_action_mdm_keychain_ms":6,"pre_action_init_ms":29,"pre_action_client_data_url_ms":0,"pre_action_migrations_ms":0,"pre_action_managed_settings_ms":0,"pre_action_ms":37,"permission_context_ms":1,"setup_import_ms":0,"setup_uds_dir_ms":3,"setup_uds_listen_ms":0,"setup_uds_publish_ms":0,"setup_uds_messaging_ms":4,"setup_hooks_snapshot_ms":0,"setup_file_watcher_ms":0,"setup_release_notes_ms":0,"setup_ms":4,"skills_load_ms":11,"tools_commands_load_ms":6,"model_catalog_decision_ms":2,"mcp_config_wait_ms":3,"mcp_config_load_ms":1,"hooks_init_ms":2,"mcp_connect_ms":1,"print_import_ms":4,"grove_check_ms":0,"headless_prologue_ms":0,"initial_messages_load_ms":0,"headless_post_load_ms":0,"input_ready_ms":85,"first_message_read_ms":86,"sdk_mcp_update_ms":0,"first_message_handle_ms":0,"first_message_handle_cpu_ms":0,"first_message_handle_loop_lag_ms":0,"mcp_prewait_ms":0,"qe_system_prompt_ms":15,"prompt_submit_hooks_ms":0,"qe_plugin_skills_load_ms":0,"init_emit_ms":0,"first_frame_wait_ms":1,"prompt_intake_ms":0},"time_origin_ms":1796919713214.593,"phase_start_ms":{"node_boot_ms":0,"settings_load_ms":18,"pre_action_mdm_keychain_ms":18,"pre_action_init_ms":25,"pre_action_client_data_url_ms":54,"pre_action_migrations_ms":54,"pre_action_managed_settings_ms":54,"pre_action_ms":18,"permission_context_ms":56,"setup_import_ms":57,"setup_uds_dir_ms":58,"setup_uds_listen_ms":61,"setup_uds_publish_ms":61,"setup_uds_messaging_ms":57,"setup_hooks_snapshot_ms":62,"setup_file_watcher_ms":62,"setup_release_notes_ms":62,"setup_ms":58,"skills_load_ms":58,"tools_commands_load_ms":64,"model_catalog_decision_ms":70,"mcp_config_wait_ms":73,"hooks_init_ms":77,"mcp_connect_ms":78,"print_import_ms":79,"grove_check_ms":84,"headless_prologue_ms":84,"initial_messages_load_ms":84,"headless_post_load_ms":84,"input_ready_ms":0,"first_message_read_ms":0,"sdk_mcp_update_ms":86,"first_message_handle_ms":86,"mcp_prewait_ms":86,"qe_system_prompt_ms":87,"prompt_submit_hooks_ms":103,"qe_plugin_skills_load_ms":104,"init_emit_ms":104}},"written_at":"2026-12-10T16:21:53.318Z"}'


def respelled(path, old, new):
    other = path.replace(old, new)
    return other if other != path and os.path.exists(other) and os.path.samefile(path, other) else None


def build_copy(test):
    build = scratch.temporary_folder(test, "lh-build-")
    os.makedirs(os.path.join(build, ".claude-plugin"))
    with open(os.path.join(build, ".claude-plugin", "plugin.json"), "w", encoding="utf-8") as handle:
        json.dump({"name": PLUGIN, "version": "2.0.0"}, handle)
    return os.path.realpath(build)


def installed_copy(config):
    installed = os.path.join(config, "plugins", "cache", MARKETPLACE, PLUGIN, "1.0.0")
    os.makedirs(os.path.join(installed, "bin"))
    record = {"version": 2, "plugins": {PLUGIN + "@" + MARKETPLACE: [{"installPath": installed}], "other@" + MARKETPLACE: [{"installPath": "elsewhere"}]}}
    with open(os.path.join(config, "plugins", "installed_plugins.json"), "w", encoding="utf-8") as handle:
        json.dump(record, handle)
    return installed


def recording_wrapper(test):
    folder = scratch.temporary_folder(test, "lh-wrapper-")
    target = real_claude.installed_claude(os.environ) or os.path.join(folder, "no-installed-cli")
    return real_claude.write_wrapper(folder, target)


def plugin_dirs(command: Sequence[str]) -> List[str]:
    return [command[index + 1] for index, word in enumerate(command) if word == "--plugin-dir"]


def loaded_in_capture(test, init: str) -> List[str]:
    transcript = os.path.join(scratch.temporary_folder(test, "lh-capture-"), "captured.jsonl")
    with open(transcript, "w", encoding="utf-8") as handle:
        handle.write(init + "\n")
    return trial.loaded_copies(transcript, CAPTURED_PLUGIN)


class Trial:
    def __init__(self, test):
        self.home = scratch.make_home(test)
        self.config = os.path.join(self.home, ".claude")
        self.installed = installed_copy(self.config)
        self.build = build_copy(test)
        self.wrapper = recording_wrapper(test)
        self.evidence = os.path.join(scratch.temporary_folder(test, "lh-results-"), "evidence", "skill")
        self.folders = [os.path.realpath(scratch.temporary_folder(test, "lh-trial-")) for _ in range(2)]
        self.environment = scratch.environment(self.home, self.wrapper)

    def arguments(self, *extra):
        return self.named("feature", self.folders, *extra)

    def named(self, name, folders, *extra):
        chosen = [part for folder in folders for part in ("--folder", folder)]
        return ["trial", "--plugin-dir", self.build, "--request", "Prepare the title.", "--evidence", self.evidence, "--name", name, *chosen, *extra]

    def run(self, *extra):
        return scratch.run_lighthouse(self.arguments(*extra), self.environment)


class TrialTest(unittest.TestCase):
    def test_a_real_session_that_loaded_another_copy_is_no_trial_of_the_build(self):
        loaded = loaded_in_capture(self, ANOTHER_COPY_INIT)
        self.assertEqual(loaded, plugin_dirs(ANOTHER_COPY_COMMAND))
        self.assertEqual(trial.problem([{"exit": 0, "loaded": loaded}], scratch.ROOT), trial.ANOTHER_COPY)

    def test_a_real_session_that_loaded_the_build_and_another_copy_is_no_trial_of_the_build(self):
        loaded = loaded_in_capture(self, BUILD_AND_ANOTHER_COPY_INIT)
        self.assertEqual(loaded, plugin_dirs(BUILD_AND_ANOTHER_COPY_COMMAND))
        self.assertEqual(len(loaded), 2)
        self.assertEqual(trial.problem([{"exit": 0, "loaded": loaded}], loaded[0]), trial.ANOTHER_COPY)

    def test_a_real_session_that_loaded_no_copy_is_no_trial_of_the_build(self):
        loaded = loaded_in_capture(self, NO_COPY_INIT)
        self.assertEqual(loaded, [])
        self.assertEqual(trial.problem([{"exit": 0, "loaded": loaded}], scratch.ROOT), trial.ANOTHER_COPY)

    def test_a_search_path_entry_of_more_parts_than_python_recurses_is_read(self):
        config = os.path.join(scratch.make_home(self), ".claude")
        deep = os.sep + os.sep.join(["part"] * 1100)
        inherited = os.pathsep.join([recording_wrapper(self), deep])
        self.assertEqual(trial.search_path(inherited, config), inherited)

    def test_a_start_that_fails_leaves_no_file_and_keeps_the_name_free(self):
        given = Trial(self)
        without_claude = {**given.environment, "PATH": os.pathsep.join(["/usr/bin", "/bin"])}
        for attempt in ("first", "again with the same name"):
            with self.subTest(attempt):
                code, stdout, _ = scratch.run_lighthouse(given.arguments(), without_claude)
                self.assertEqual(code, 2)
                error = json.loads(stdout)["error"]
                self.assertIn("trial 1 cannot start", error)
                self.assertIn(given.folders[0], error)
                self.assertEqual(os.listdir(given.evidence), [])

    def test_two_spellings_of_one_folder_are_one_folder(self):
        given = Trial(self)
        folder = respelled(given.folders[0], "lh-trial-", "LH-TRIAL-")
        installed = respelled(os.path.join(given.installed, "bin"), os.path.join("plugins", "cache"), os.path.join("plugins", "CACHE"))
        if not (folder and installed):
            self.skipTest("this file system tells the spellings of a folder apart")
        with self.subTest("one folder given in two spellings"):
            code, stdout, _ = scratch.run_lighthouse(given.named("twice", [given.folders[0], folder]), given.environment)
            self.assertEqual(code, 2)
            self.assertIn("error", json.loads(stdout))
            self.assertEqual(real_claude.calls(given.wrapper), [])
        with self.subTest("the installed copy on the search path in another spelling"):
            inherited = os.pathsep.join([installed, given.wrapper])
            self.assertEqual(trial.search_path(inherited, given.config), given.wrapper)

    def test_it_refuses_before_any_session_starts(self):
        owned = ("-p", "--print", "--plugin-dir", "--settings", "--setting-sources", "--output-format", "--model", "--effort")
        refusals = {
            **{"{} passed on, which the command sets itself".format(flag): (lambda flag: lambda given: given.run("--", flag, "value"))(flag) for flag in owned},
            "a flag the command sets itself, joined to its value": lambda given: given.run("--", "--model=haiku"),
            "a request that reads as a flag": lambda given: scratch.run_lighthouse(
                ["trial", "--plugin-dir", given.build, "--request=--plugin-dir=/another/copy", "--evidence", given.evidence, "--name", "feature", "--folder", given.folders[0]],
                given.environment,
            ),
            "a word ahead of the separator that the command does not know": lambda given: given.run("stray"),
            "a request that begins with one dash": lambda given: given.run("--request=-x"),
            **{
                "the separator given as the value of {}".format(flag): (lambda flag: lambda given: given.run(flag + "=--"))(flag)
                for flag in ("--model", "--effort", "--request", "--name")
            },
            "a missing folder": lambda given: given.run("--folder", os.path.join(given.folders[0], "absent")),
            "a file given as a folder": lambda given: given.run("--folder", os.path.join(given.build, ".claude-plugin", "plugin.json")),
            "a folder given twice": lambda given: given.run("--folder", given.folders[0]),
            "an empty request": lambda given: scratch.run_lighthouse(
                ["trial", "--plugin-dir", given.build, "--request", " ", "--evidence", given.evidence, "--name", "feature", "--folder", given.folders[0]],
                given.environment,
            ),
            "a name that is not one file name": lambda given: scratch.run_lighthouse(
                ["trial", "--plugin-dir", given.build, "--request", "x", "--evidence", given.evidence, "--name", "../feature", "--folder", given.folders[0]],
                given.environment,
            ),
        }
        for name, attempt in refusals.items():
            with self.subTest(name):
                given = Trial(self)
                code, stdout, _ = attempt(given)
                self.assertEqual(code, 2)
                self.assertIn("error", json.loads(stdout))
                self.assertEqual(real_claude.calls(given.wrapper), [])
                self.assertFalse(os.path.exists(os.path.dirname(given.evidence)))

    def test_it_never_overwrites_evidence(self):
        for kept_name in ("feature-2.jsonl", "feature-2.stderr"):
            with self.subTest(kept_name):
                given = Trial(self)
                os.makedirs(given.evidence)
                kept = os.path.join(given.evidence, kept_name)
                with open(kept, "w", encoding="utf-8") as handle:
                    handle.write("earlier\n")
                code, stdout, _ = given.run()
                self.assertEqual(code, 2)
                self.assertIn(kept, json.loads(stdout)["error"])
                self.assertEqual(real_claude.calls(given.wrapper), [])
                self.assertEqual(os.listdir(given.evidence), [kept_name])
                with open(kept, encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), "earlier\n")
        with self.subTest("a link that leads nowhere"):
            given = Trial(self)
            os.makedirs(given.evidence)
            link = os.path.join(given.evidence, "feature-2.jsonl")
            os.symlink(os.path.join(given.evidence, "absent"), link)
            code, stdout, _ = given.run()
            self.assertEqual(code, 2)
            self.assertIn(link, json.loads(stdout)["error"])
            self.assertEqual(real_claude.calls(given.wrapper), [])
            self.assertEqual(os.listdir(given.evidence), ["feature-2.jsonl"])
            self.assertTrue(os.path.islink(link))

    def test_a_build_without_a_plugin_manifest_is_refused(self):
        given = Trial(self)
        os.remove(os.path.join(given.build, ".claude-plugin", "plugin.json"))
        code, stdout, _ = given.run()
        self.assertEqual(code, 2)
        self.assertIn("error", json.loads(stdout))
        self.assertEqual(real_claude.calls(given.wrapper), [])


if __name__ == "__main__":
    unittest.main()
