"""Placeholder for Azure Boards integration client."""


def create_work_item(fields: dict) -> dict:
    """
    Create a new work item in Azure Boards.

    Input:
        fields (dict): Field values for the new work item (e.g., title,
            description, work item type, area path, etc.).

    Output:
        dict: The created work item's data as returned by Azure DevOps
            (including its ID and URL).

    Purpose:
        Pushes validated, extracted data into Azure Boards as a new
        work item, connecting the copilot's output to the delivery
        tracking system.
    """
    pass


def get_work_item(work_item_id: int) -> dict:
    """
    Retrieve an existing work item from Azure Boards by its ID.

    Input:
        work_item_id (int): The numeric ID of the work item.

    Output:
        dict: The work item's data as returned by Azure DevOps.

    Purpose:
        Allows the copilot to look up existing work items, e.g., for
        deduplication or status checks before creating new ones.
    """
    pass
