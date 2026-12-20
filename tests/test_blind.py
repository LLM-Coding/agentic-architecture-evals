"""Blind runs: nothing around a workspace may tell the subject what is tested.

Traces: issue #5, acceptance criterion "The run is blind";
PRD measurement rules "Runs are isolated" and "Runs are blind"; spike 001.
"""

from aaevals.blind import blind_problems, create_run_area, instruction_files_above, shadowing_files_in
from conftest import write


def test_run_area_gives_workspace_and_profile_a_parent_directory_of_their_own(tmp_path):
    area = create_run_area(tmp_path)

    assert area.directory.parent == tmp_path
    assert area.workspace.parent == area.directory
    assert area.profile.parent == area.directory
    assert list(area.directory.iterdir()) == [area.profile]


def test_profile_starts_empty_and_workspace_is_left_to_the_variant(tmp_path):
    area = create_run_area(tmp_path)

    assert list(area.profile.iterdir()) == []
    assert not area.workspace.exists()


def test_two_run_areas_never_share_a_directory(tmp_path):
    first, second = create_run_area(tmp_path), create_run_area(tmp_path)

    assert first.directory != second.directory


def test_directory_names_are_neutral(tmp_path):
    area = create_run_area(tmp_path)

    for path in (area.directory, area.workspace, area.profile):
        assert path.name.isalnum() and len(path.name) == 8


def test_instruction_file_in_a_parent_directory_is_found(tmp_path):
    agents = write(tmp_path / "AGENTS.md", "Be kind.\n")
    claude = write(tmp_path / "project" / ".claude" / "CLAUDE.md", "Be brief.\n")
    workspace = tmp_path / "project" / "area" / "workspace"
    workspace.mkdir(parents=True)

    assert set(instruction_files_above(workspace)) >= {agents, claude}


def test_instruction_file_in_the_workspace_itself_is_not_above_it(tmp_path):
    workspace = tmp_path / "workspace"
    write(workspace / "AGENTS.md", "Part of the variant.\n")

    assert [path for path in instruction_files_above(workspace) if tmp_path in path.parents] == []


def test_claude_md_anywhere_in_the_workspace_shadows_agents_md(tmp_path):
    workspace = tmp_path / "workspace"
    write(workspace / "AGENTS.md", "Allowed.\n")
    root = write(workspace / "CLAUDE.md", "Shadows.\n")
    nested = write(workspace / "docs" / "CLAUDE.local.md", "Shadows, too.\n")

    assert shadowing_files_in(workspace) == [root, nested]


def test_blind_area_outside_the_repository_has_no_problems(tmp_path):
    repository = tmp_path / "repository"
    repository.mkdir()
    area = create_run_area(tmp_path / "elsewhere")
    area.workspace.mkdir()

    assert [problem for problem in blind_problems(area, repository) if str(tmp_path) in problem] == []


def test_workspace_inside_the_repository_is_a_problem(tmp_path):
    area = create_run_area(tmp_path / "repository" / "scratch")
    area.workspace.mkdir()

    assert "the workspace lies inside the repository" in blind_problems(area, tmp_path / "repository")


def test_instruction_file_above_the_workspace_is_a_problem(tmp_path):
    agents = write(tmp_path / "elsewhere" / "AGENTS.md", "Be kind.\n")
    area = create_run_area(tmp_path / "elsewhere")
    area.workspace.mkdir()

    assert f"an instruction file lies above the workspace: {agents}" in blind_problems(area, tmp_path / "repository")


def test_claude_md_in_the_workspace_is_a_problem(tmp_path):
    area = create_run_area(tmp_path / "elsewhere")
    write(area.workspace / "CLAUDE.md", "Shadows.\n")

    assert "the workspace holds CLAUDE.md, which silences AGENTS.md" in blind_problems(area, tmp_path / "repository")


def test_profile_with_content_is_a_problem(tmp_path):
    area = create_run_area(tmp_path / "elsewhere")
    area.workspace.mkdir()
    write(area.profile / "CLAUDE.md", "My private notes.\n")

    assert "the profile is not empty" in blind_problems(area, tmp_path / "repository")
