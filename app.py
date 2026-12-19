if __name__ == "__main__":
    import multiprocessing as mp

    mp.freeze_support()

    from pawclick.gui.app import main

    main()
