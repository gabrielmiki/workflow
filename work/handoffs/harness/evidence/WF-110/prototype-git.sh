set -eu
rm -rf w; mkdir w; cd w
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@x GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@x
git init -q --bare -b main origin.git
git init -q -b main work; cd work
echo a>a; mkdir bench; echo 'docs/benchmarks/' > .gitignore; git add -A; git commit -qm one
git remote add origin ../origin.git; git push -q origin main
git switch -qc feat/measured; echo b>b; git add b; git commit -qm two; echo dirty>>a; echo staged>s; git add s
# origin/main moves on, this checkout does not know
git clone -q ../origin.git ../other; (cd ../other; echo c>c; git add c; git commit -qm three; git push -q origin main)
before=$(git rev-parse feat/measured main; git status --porcelain)
git fetch -q --no-tags --no-write-fetch-head origin +HEAD:refs/bench/base
base=$(git rev-parse refs/bench/base); echo "base is the remote tip: $( [ $base = $(git -C ../origin.git rev-parse main) ] && echo yes || echo no)"
ix=$(mktemp -u)
blob=$(printf 'report\n' | git hash-object -w --stdin)
GIT_INDEX_FILE=$ix git read-tree $base
printf '100644 %s\tdocs/benchmarks/RUN/report.md\n' $blob | GIT_INDEX_FILE=$ix git update-index --add --index-info
tree=$(GIT_INDEX_FILE=$ix git write-tree); rm -f $ix
c=$(printf 'bench: results of RUN\n' | git commit-tree $tree -p $base)
git update-ref refs/heads/bench/results-RUN $c ''
echo "diff to base:"; git diff --name-status $base bench/results-RUN
after=$(git rev-parse feat/measured main; git status --porcelain)
[ "$before" = "$after" ] && echo "checkout, index and branches unchanged" || echo CHANGED
set +e; git update-ref refs/heads/bench/results-RUN $c '' ; echo "second create exit=$?"; set -e
git push -q origin refs/heads/bench/results-RUN:refs/heads/bench/results-RUN; git -C ../origin.git branch
git remote set-url origin /nonexistent; set +e; GIT_TERMINAL_PROMPT=0 git push -q origin bench/results-RUN; echo "push without remote exit=$?"
