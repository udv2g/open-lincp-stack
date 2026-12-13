<!-- SPDX-License-Identifier: BSD-3-Clause -->
<!-- Copyright (c) 2026, Systems and Standards Group, Institute of Energy Conversion, University of Delaware -->

# How this code was written, and the limits of the checks on it

The generator and the ports were developed under a clean-room protocol. The implementer sessions that wrote them worked from written specifications, public
standards, reference manuals, the open-source BSD-3 LIN core in `upstream/`, and our own firmware sources. They did not work from the vendor's LIN stack or its
configuration tool.

Every tool call recorded up to 2026-12-04 was audited against the list of restricted material. Each read that the audit found was classified, and our code was
compared with the files read: by copied 8-token runs, whole lines and hashes. Apart from a handful of literal lines in internal build scripts, which were
rewritten, no run of our code was found in a restricted file. A scripted check of the recorded tool calls now runs to 13 December 2026 (UTC) and, since the
previous pass, which ended on 4 December 2026, shows no working run that wrote to this repository opening a file under a restricted path, apart from the
approved automated comparison behind residuals 7 and 11, whose program read those files to compare them with our code; that run wrote only internal review
records and tools, which are not part of this published tree. The check sees only a listed path written out in the call itself.

These checks have limits. We publish them below as residuals: what each check could not settle, how far it got, and what would settle the rest.

## How to read a residual

Each residual gives five fields:

* **Verdict.** CLEAN: no read content was shown to reach this repository. CLEAN within the method's limits: the same, with the limits of residuals 8 and 9
  below still applying. UNDETERMINED: the records cannot settle it either way. A route from a read into this repository counts against us only when it is
  *shown*, with the read, the run and the write. A read followed in time by a write is UNDETERMINED, not a copy.
* **Checked:** the population (how many reads, over what dates) and the method.
* **Not checked:** what was left out, and why.
* **Bound:** the most the unchecked part could hide.
* **What would settle it.**

A *working run* below is one continuous piece of recorded work (its tool calls and the size of each answer). The audit reads which tool was called, on which
path, and how much came back. It never reads what came back.

Residuals 7, 10 and 11 were reviewed again in December 2026 by reviewers with no part in the earlier audits, and the parts of 7 and 11 that they left open
were then checked further. Their verdicts are given here.

## The residuals

### 1. Ideas

* **Verdict:** UNDETERMINED, as a limit of the method.
* **Checked:** copied text (8-token runs, whole lines, hashes). Memory addresses are the one restated fact that was tested, and no match was found.
* **Not checked:** a fact learned from a read and restated in our own words or code. No method we hold tests that.
* **Bound:** none can be stated.
* **What would settle it:** no known method. The checks are named as copy and hash checks, and ideas are not claimed to be tested.

### 2. Work that never reached this repository

* **Verdict:** outside this statement.
* **Checked:** nothing. Scratch copies and other folders are not in the record.
* **Not checked:** all of it, by definition.
* **Bound:** it does not touch this repository's contents, which are all that this statement covers.
* **What would settle it:** not applicable.

### 3. Where one file of our own firmware project came from

* **Verdict:** UNDETERMINED.
* **Checked:** the file's memory layout, against the restricted material, for addresses: no match.
* **Not checked:** the file's origin. That the project began as a compiler's wizard project rests on the maintainers' word. Checking it needs that project's
  tree, which the reviewers may not open.
* **Bound:** one file, whose addresses were checked.
* **What would settle it:** a check of that project's history by someone allowed to open it.

### 4. Which folder some of the scanned files came from

* **Verdict:** UNDETERMINED for 21 files.
* **Checked:** the copy scan compared our code with 52 labelled files. 30 of them are byte-equal to a file in this repository's history, or to our patched copy
  of the open core.
* **Not checked:** for the other 21, which folder each came from rests on a lookup, not on a hash.
* **Bound:** the scan itself compared all 52. Only the folder of these 21 is open. None of them has a same-named file in the vendor packages we hold, except one,
  which carries our own generator's banner.
* **What would settle it:** a hash comparison of each of the 21, by someone allowed to open the folders they may have come from.

### 5. Which role a working run had

* **Verdict:** UNDETERMINED.
* **Checked:** the role logs, where a run has a row.
* **Not checked:** the role of a run with no row. It was read from the run's first instruction, which the reviewers do not read, by rule.
* **Bound:** a misread role could hide a run that read material its role did not allow. Its reads are still counted in residual 7.
* **What would settle it:** a reading of each run's first instruction, by someone allowed to read it.

### 6. Reads of files that no longer exist

* **Verdict:** UNDETERMINED.
* **Checked:** each read, with the size of its answer. They are 40 reads in one audit list and 52 in another, all of scratch copies.
* **Not checked:** what the files held. The copies were deleted.
* **Bound:** at most what each read returned.
* **What would settle it:** nothing now. The files are gone.

### 7. Reads outside the protocol's working folders that no role log disclosed

2,408 reads in 101 working runs, from 2026-10-15 to 2026-11-22. Beside them, 1,883 more reads outside those folders were marked as having no role-log row:
864 in 42 further runs, and 1,019 in 18 of the 101 runs. The 42 runs are placed in the parts below with the 101, and the parts' counts include their 864
reads. The other 1,019 are not in the parts' counts or bounds, except in the last part, whose check also took in the content of its share (51 reads, about
0.53 MB).

* *No content returned* (6 runs, 7 reads).
  * **Verdict:** CLEAN.
  * **Checked:** each read's tool, outcome and answer size.
  * **Not checked:** reads the audit cannot see (residual 8).
  * **Bound:** nothing was returned.
  * **What would settle it:** settled.
* *Content returned, nothing written into this repository afterwards* (100 runs, 2,448 reads, about 6.4 MB returned).
  * **Verdict:** CLEAN within the method's limits.
  * **Checked:** after each run's first content read: every file write, every shell write target, and every commit of this repository made inside the run's
    tool calls.
  * **Not checked:** shell write targets that could not be resolved (a variable, an unknown directory), script bodies, and content carried in later by another
    run or by hand.
  * **Bound:** at most the content those runs were shown, and only through those channels.
  * **What would settle it:** a copy test of this repository's history against the files read, once the files are named, by someone permitted to read the
    material.
* *Content returned and nothing written, but a commit inside the run's own calls that has no recorded author* (9 runs, 405 reads, 1.7 MB; 22 commits made
  over eleven days, 2026-10-28 to 2026-11-07).
  * **Verdict:** CLEAN within the method's limits. Twenty are traced to runs outside this group, so they are clean for this item within the limits of the
    method. The other two show no copy of what either run that could have made them had read.
  * **Checked:** all twenty-two, using version-control metadata, timing records and the role record. One is traced by a recorded commit command; the others
    by which run created the branch or was running at every commit of it. The two not traced were compared, by runs of 12 tokens or more, with what each of
    the two runs that had a call open at them had read.
  * **Not checked:** the commands themselves and the contents of the twenty traced commits. Version control's own local history does not reach back to those
    dates.
  * **Bound:** the two compared commits change seven lines between them. Thirteen of the twenty traced ones belong to runs that also read outside the
    protocol's working folders; they are not cleared here and fall under the next part, for runs that read and then wrote.
  * **What would settle it:** nothing further for copied text in the two; a fuller extraction of the recorded commit commands would name the run that made
    each.
* *Content returned, then a write into this repository* (28 runs, 412 reads, 0.84 MB, October and November 2026; mostly the development work of October,
  before or as the role logs began).
  * **Verdict:** CLEAN within the method's limits, for all 28 runs.
  * **Checked:** an automated comparison of everything each run wrote or committed afterwards, and the current files, against what it had read; no run of 12
    tokens or more copied from that material's code or design.
  * **Not checked:** ideas or facts restated in other words, shorter runs, and carriage by another run. Matches were judged from our side only.
  * **Bound:** at most about 1.4 MB of material returned to those runs, and only in those forms.
  * **What would settle it:** a side-by-side reading by someone permitted to read the material.

### 8. Reads the audit cannot see

* **Verdict:** UNDETERMINED, as a limit of the method.
* **Checked:** every recorded tool call whose own text names a path.
* **Not checked:** a path reached through an earlier change of directory, a variable, a link or a script; and records that were lost or compacted.
* **Bound:** none can be stated. The audit is an audit of recorded tool calls, and is named as one.
* **What would settle it:** no known method.

### 9. Shell writes that cannot be timed against reads

* **Verdict:** UNDETERMINED, as a limit of the method.
* **Checked:** writes by the file-editing tools, timed against reads. The copy and derivation checks of our code stand in for the rest.
* **Not checked:** writes by shell redirection, in-place edits, generators and git.
* **Bound:** what such a write could carry is still subject to the copy checks above, for the files the audit found.
* **What would settle it:** no known method.

### 10. Five early script bodies that named a restricted path

* **Verdict:** CLEAN. Five shell commands of one day (2026-11-22, a ten-minute window) carried a Python script whose text named an absolute path of restricted
  material. None of the five opened, read, listed, searched or ran that path.
* **Checked:** a static program parsed each script and followed every restricted name through the code. For three scripts it showed the name was only text
  written into files that are not restricted material. An outside reviewer read the other two scripts' inputs. One edited the access guard's own configuration
  text, and the other added rows to a log of rulings.
* **Not checked:** what the commands returned, which is never read, by rule. The program cannot see a path built at run time from pieces that do not themselves
  name restricted material. The limits of residuals 8 and 9 still apply.
* **Bound:** at most 707 bytes came back for any one command, and 1,705 bytes for all five. Each answer came from commands or file searches that named no
  restricted path.
* **What would settle it further:** nothing is needed for this verdict. Reading the returned text, by someone permitted to read the material, would confirm the
  bound.

### 11. Four working runs of a separate J3068 reference project

These four runs, in that project's own folder and with no role-log row, made 49 undisclosed reads of the project's private working files (2026-11-20 to
2026-12-12). They are counted as work outside the protocol.

* *This repository.*
  * **Verdict:** CLEAN within the method's limits.
  * **Checked:** all their file writes (none). All their shell write targets: one copy of a file byte-equal to one already published here, made at the
    maintainers' direction and never committed. All 665 commits of this repository in their time windows: the five made inside their calls each have another
    writer.
  * **Not checked:** unresolved shell targets and script bodies.
  * **Bound:** content could have reached this repository only through those.
  * **What would settle it:** a copy test against the files read, by someone permitted to read the material.
* *A separate working copy used for the J3068 reference work.*
  * **Verdict:** UNDETERMINED for one commit of two network description files. The copy has since been discarded, so nothing of it is left to publish.
  * **Checked:** no commit of that time, and no file of those names, is in this repository's history. The maintainers state that the copy was discarded.
  * **Not checked:** the files themselves, which no longer exist.
  * **Bound:** that copy only, and it no longer exists; nothing shows it reached this repository.
  * **What would settle it:** nothing further; nothing of the copy is left to test or publish.
