Contributing to hug
=========
Looking for a growing and useful open source project to contribute to?
Want your contributions to be warmly welcomed and acknowledged?
Want a free project t-shirt to show you're a contributor?
Welcome! You have found the right place.

hug is growing quickly and needs awesome contributors like *you* to help the project reach its full potential.
From reporting issues, writing documentation, implementing new features, fixing bugs and creating logos to providing additional usage examples - any contribution you can provide will be greatly appreciated and acknowledged.

Getting hug set up for local development
=========
Use Python 3.12 for the development environment. From a clone of the repository
with a virtual environment activated, run the following commands.

```sh
python -m pip install -r requirements/development.txt
python -m pip install -e .
python -m pytest -m "not extnetwork"
```

Use `python -m tox` for the compatibility matrix. The base test dependencies
are in `requirements/build_common.txt`. The development environment also
exercises ujson. The full suite includes external HTTP and DNS checks.

Making a contribution
=========
Congrats! You're now ready to make a contribution! Use the following as a guide to help you reach a successful pull-request:

1. Check the [issues page](https://github.com/timothycrosley/hug/issues) on GitHub to see if the task you want to complete is listed there.
    - If it's listed there, write a comment letting others know you are working on it.
    - If it's not listed in GitHub issues, go ahead and log a new issue. Then add a comment letting everyone know you have it under control.
        - If you're not sure if it's something that is good for the main hug project and want immediate feedback, you can discuss it [here](https://gitter.im/timothycrosley/hug).
2. Create an issue branch for your local work `git checkout -b issue/$ISSUE-NUMBER`.
3. Do your magic here.
4. Run `clean` to automatically sort your imports according to pep-8 guidelines.
5. Ensure your code matches hug's latest coding standards defined [here](https://github.com/timothycrosley/hug/blob/develop/CODING_STANDARD.md). It's important to focus to focus on making your code efficient as hug is used as a base framework for several performance critical APIs.
7. Submit a pull request to the main project repository via GitHub.

Thanks for the contribution! It will quickly get reviewed, and, once accepted, will result in your name being added to the ACKNOWLEDGEMENTS.md list :).

Getting a free t-shirt
=========
![hug t-shirt](https://raw.github.com/timothycrosley/hug/develop/artwork/t-shirt.png)

Once you have finished contributing to the project, send your mailing address and shirt size to timothy.crosley@gmail.com, with the title hug Shirt for @$GITHUB_USER_NAME.

When the project has reached 100 contributors, I will be sending every one of the original hundred contributors a t-shirt to commemorate their awesome work.

Thank you!
=========
I can not tell you how thankful I am for the hard work done by hug contributors like you. hug could not be the exciting and useful framework it is today without your help.

Thank you!

~Timothy Crosley

## Publishing stable Hug 2 releases

Update the package version, changelog and supported version on `develop`.
Wait for the compatibility tests to pass. Tag that commit with the exact
version (for example `2.7.2`) and publish a stable GitHub release for the
tag. Use the GitHub UI or an authenticated maintainer's GitHub CLI.

The [publish workflow](.github/workflows/publish.yml) checks that the commit
is in the history of `develop`, builds both distributions and tests the
installed wheel. Only the upload job uses the `pypi` environment and PyPI
Trusted Publishing. The final job checks both public hashes and a fresh
installation. Branch pushes, draft releases, prereleases and Hug 3 releases
do not publish through this workflow.

If verification fails, check the release files on PyPI before retrying.
When both files are present, rerun only the failed verification job.
